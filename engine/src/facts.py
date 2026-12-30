"""Append-only project facts. Claims are exact fields, never free-text entailment."""
import datetime as dt
import json,re
from pathlib import Path
from memory import scoped,sha,now,MAX_FILE
HEADER='# 项目事实台账 v1\n\n```json\n'
END='\n```\n'

def check(test,msg):
    if not test:raise ValueError(msg)

def day(x):
    check(isinstance(x,str) and dt.date.fromisoformat(x).isoformat()==x,'EXPECTED_YYYY_MM_DD')
    return x

def options(sub):
    ask = sub.add_parser('ask', help='Verify a project question against registered facts')
    ask.add_argument('query')
    ask.add_argument('--project', required=True)
    ask.add_argument('--at', help='Effective date (YYYY-MM-DD)')
    for cmd in ['fact-add','fact','verify']:
        p=sub.add_parser(cmd)
        p.add_argument('--project',required=True)
        if cmd=='fact':
            p.add_argument('key')
            p.add_argument('--at')
        else:
            p.add_argument('--input',type=Path,required=True)
        if cmd=='fact-add':
            for k in ['expected','task','evidence']:p.add_argument('--'+k,required=True)

def text(x,limit=120):
    check(isinstance(x,str) and 0<len(x)<=limit and x.strip()==x and x.isprintable(),'BAD_TEXT')
    return x

def format_ledger(rows):
    return HEADER+json.dumps(rows,ensure_ascii=False,indent=2)+END

def fields(row,prior,scope):
    check(isinstance(row,dict) and set(row)=={'id','key','value','unit','kind','from','until','replaces','source','sha256','quote','authority','recorded'},'INVALID_FACT_FIELDS')
    check(re.fullmatch('[A-Za-z0-9_-]{1,64}',text(row['id'])) and row['id'] not in prior,'BAD_ID')
    for k in ['key','value','authority','recorded']:text(row[k])
    if row['unit']!='':text(row['unit'],32)
    check(row['kind'] in ('proposal','confirmed'),'BAD_KIND')
    start=day(row['from'])
    check(row['until'] is None or day(row['until'])>start,'BAD_INTERVAL')
    check(row['source'] in scope and row['source'].startswith('项目/') and re.fullmatch('[0-9a-f]{64}',row['sha256']),'SOURCE_OUT_OF_SCOPE')
    q=text(row['quote'],350)
    check(row['key'] in q and re.search(r'(?<![0-9A-Za-z.+-])'+re.escape(row['value'])+r'\s*'+re.escape(row['unit'])+r'(?![0-9A-Za-z.])',q),'VALUE_OR_UNIT_MISMATCH')
    if row['kind']=='confirmed':
        # Only one positive key/value statement per evidence line.
        marker=r'(?:已验收|已确认|已生效|正式采用|已上线|approved|confirmed)'
        pattern=marker+r'\s*[:：]?\s*'+re.escape(row['key'])+r'\s*(?:=|为|:|：)\s*'+re.escape(row['value'])+r'\s*'+re.escape(row['unit'])+r'[。.]?$'
        check(re.fullmatch(r'(?:[0-9]{4}-[0-9]{2}-[0-9]{2} )?'+pattern,q),'REQUIRE_EXACT_CONFIRMED_KEY_VALUE')
        if re.match(r'[0-9]{4}-[0-9]{2}-[0-9]{2} ',q):check(q[:10]==start,'DATE_MISMATCH')
        check(not re.search(r'建议|草案|拟定|候选|计划|待定|尚未|未确认|未生效|不采用|未通过|取消|提案|propos|draft|pending|not\b',q,re.I),'TENTATIVE_SOURCE')

    refs=row['replaces']
    check(isinstance(refs,list) and len(refs)==len(set(refs)),'BAD_REPLACEMENT')
    for ref in refs:
        old=prior.get(ref)
        check(old and old['key']==row['key'] and old['from']<=start and row['kind']=='confirmed','BAD_REPLACEMENT')

def guidance(reason, answers, candidates, matches):
    """Return an evidence grade, never a probability or a substitute for approval."""
    if not reason:
        inferred = any(a['match'] != 'exact' for a in answers)
        return dict(confidence='medium' if inferred else 'high', clarification=None,
                    basis='verified_relation' if inferred else 'verified_field')
    choices = list(matches)[:3] if matches else list(dict.fromkeys(c['key'] for c in candidates))
    prompts = {
        'specify_date': '请确认具体日期和要核对的状态。若是当天发生的事件，能提供当日记录吗？',
        'ambiguous_fields': '有多个可能的字段，请确认要查哪个对象和字段？',
        'missing_field': '还缺一个字段，请分别给出两项的完整名称。',
        'incompatible_measure': '字段的单位或时间精度与问法不一致，请核对登记口径。',
        'incomplete_evidence': '候选证据不全，可以把问题拆成单个字段分别核对吗？',
        'unknown': '没有当日有效的确认记录，能提供有效日期或已确认的原文吗？',
        'decision_conflict': '同项目存在与台账不一致的决议，请核对生效日、适用范围和正式替代记录。',
        'scope_unverified': '当前记录不能证实所问范围，请提供对应合同、批次或适用条款。',
        'unclear_scope': '请明确适用的合同、订单类别或批次，再核对相应范围的记录。',
        'conflict': '同一字段存在相互冲突的有效记录，哪份是当前生效的依据？',
        'stale': '来源已经变化，能提供重新核对后的原文吗？',
        'ambiguous_target': '请明确最终要查询的对象和属性，排除项不会作为答案。',
        'missing_reason': '尚无能说明本次决定原因的有效证据，能提供相应的正式说明吗？',
        'missing_event': '当日有效的状态不能证明事件发生或未发生。能提供对应事件或日期记录吗？',
        'missing_authority': '需要确认这次决定的审批人或决策主体，能提供批准记录吗？',
        'unverified_change': '所述变更与已登记的前后值不符，请核对日期、数值和单位。',
        'missing_target': '目标字段未完整匹配，请提供缺少的对象、属性或已确认的原文。',
        'no_ledger': '这个项目还没有事实台账，请提供要核对的原文或笔记名称。',
    }
    if reason and reason.startswith('role_target_'):
        from role_target import HINTS
        return dict(confidence='low', basis=reason,
                    clarification=dict(question=HINTS[reason.removeprefix('role_target_')],
                                       fields=[], retry='ask'))
    prompt = prompts.get(reason, '请补充要查的对象和具体属性，或者给出完整字段名。')
    return dict(confidence='low', basis=reason,
                clarification=dict(question=prompt, fields=choices, retry='ask'))

class Ledger:
    def __init__(self,m,project):
        self.m,self.project=m,project
        self.files=m.gate()['files']
        self.scope=scoped(self.files,project)
        self.name=f'项目/{project}/事实台账.md'
        self.version=self.files.get(self.name)
        self.rows=[]
        if self.version:
            content=m.read(self.name,limit=MAX_FILE,checked_files=self.files)['text']
            check(content.startswith(HEADER) and content.endswith(END),'INVALID_LEDGER')
            self.rows=json.loads(content[len(HEADER):-len(END)])
            check(isinstance(self.rows,list) and format_ledger(self.rows)==content,'INVALID_LEDGER')
        self.prior={}
        for row in self.rows:
            fields(row,self.prior,self.scope)
            self.prior[row['id']]=row
    def live(self,row):
        if self.scope.get(row['source'])!=row['sha256']:return False
        body=self.m.read(row['source'],limit=MAX_FILE,checked_files=self.scope)['text']
        return row['quote'] in (l.strip() for l in body.splitlines())
    def add(self,data,expected,task,evidence):
        check(expected==(self.version or 'absent'),'STALE_LEDGER')
        check(isinstance(data,dict) and 'recorded' not in data,'INVALID_FACT')
        row=dict(data,recorded=now())
        fields(row,self.prior,self.scope)
        check(self.live(row),'STALE_SOURCE_OR_QUOTE_NOT_EXACT_LINE')
        return self.m.commit(self.name,format_ledger(self.rows+[row]).encode(),self.version,task,evidence)
    def lookup(self,key,at=None):
        date=day(at if at is not None else dt.date.today().isoformat())
        past=[r for r in self.rows if r['key']==text(key) and r['from']<=date]
        replaced={x for r in past for x in r['replaces']}
        active=[r for r in past if r['id'] not in replaced and (not r['until'] or date<r['until'])]
        facts=[r for r in active if r['kind']=='confirmed']
        stale=[r['id'] for r in active if not self.live(r)]
        state='unknown'
        if any(r['id'] in stale for r in facts):state='stale'
        elif len({(r['value'],r['unit']) for r in facts})>1:state='conflict'
        elif facts:
            from decisions import conflicts
            state='decision_conflict' if conflicts(self,key,date,facts) else 'confirmed'
        return dict(result=state,project=self.project,key=key,at=date,version=self.version or 'absent',
                    value=facts[0]['value'] if state=='confirmed' else None,
                    unit=facts[0]['unit'] if state=='confirmed' else None,
                    evidence=[r for r in facts if r['id'] not in stale],
                    proposals=[r for r in active if r['kind']=='proposal' and r['id'] not in stale],stale=stale,
                    replaced=sorted(replaced))
    def ask(self, query, at=None, *, today=None):
        """Answer only named, live facts within this ledger's verified project snapshot."""
        import ranking
        check(isinstance(query, str) and 0 < len(query.strip()) <= 500, 'INVALID_QUERY')
        dates = re.findall(r'(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)', query)
        for date in dates:
            day(date)
        if at:
            dates.append(day(at))
        reference = day(today or dt.date.today().isoformat())
        when = dates[0] if dates else reference
        relative = re.findall('昨天|前天|今天|明天', query)
        ambiguous_day = False
        if relative:
            offset = {'前天': -2, '昨天': -1, '今天': 0, '明天': 1}[relative[0]]
            base = dt.date.fromisoformat(reference)
            resolved = (base + dt.timedelta(days=offset)).isoformat()
            ambiguous_day = (len(relative) != 1 or any(d != resolved for d in dates)
                             or offset > 0 or bool(re.search('从|以来|截至|之前|之后|昨晚|上午|下午|今晚|早上|晚上', query)))
            when = resolved
        # Check the whole catalogue for collisions, including fields below rank three.
        keys = dict.fromkeys(r['key'] for r in self.rows)
        intents = ranking.interpret(query)
        matches = {}
        for key in keys:
            match = ranking.field_match(query, key)
            if intents:
                # Shorter names embedded in a different subject must not win.
                if ranking.normalize(key) not in intents:
                    continue
                match = match or 'semantic'
            if match:
                matches[key] = match
        # A follow-up can name one registered field verbatim. Still run date,
        # conflict, scope, source and proposal checks against the current ledger.
        if query.strip() in keys:
            matches = {query.strip(): 'exact'}
        import focus
        request = None if query.strip() in keys else focus.plan(query, keys)
        import intent
        route = intent.route(query, keys, request)
        if route is not None:
            request = route.request
        if request is not None:
            matches = {key: matches.get(key, 'phrase') for key in request.keys}
        rows = ((r['quote'], r['key'], dict(id=r['id'], path=r['source'], key=r['key']))
                for r in self.rows if request is None or r['key'] in matches)
        search = request.text if request and 0 < len(request.text) <= 500 else query
        _, candidates = ranking.rank(search, rows, 3, field_matches=matches)

        def finish(reason=None, answers=None):
            check(self.files == self.m.gate()['files'], 'SOURCE_CHANGED')
            note = '候选只供核查。仅可引用 answers 中已确认的字段与来源。'
            if reason == 'specify_date' and relative:
                note += '请核对具体日期和当日记录。长期有效的状态不能证明某天发生过事件。'
            output = guidance(reason, answers, candidates, matches)
            if reason == 'no_ledger':
                output['sources'] = self.m.search(query, 3, self.project)['results']
                check(self.files == self.m.gate()['files'], 'SOURCE_CHANGED')
            return dict(result='review' if reason else 'confirmed', project=self.project,
                        at=when, reason=reason, answers=answers or [], candidates=candidates,
                        version=self.version, note=note, **output)

        if ambiguous_day or len(set(dates)) > 1 or ((relative or at is None) and re.search(
                r'\d{4}[年/.\-]|\d{1,2}月\d{1,2}日|上个月|去年|上周|下周', re.sub(r'\d{4}-\d{2}-\d{2}', '', query))):
            return finish('specify_date')
        if not keys:
            return finish('no_ledger')
        if relative and route is None:
            # A fact valid on a day is not proof an event occurred on that day.
            state = matches and all(k.endswith(('进度', '状态', '待办事项', '剩余工作')) for k in matches)
            if ((relative[0] != '今天' and not state)
                    or re.search('发生|为什么|为何|原因|停工|停下|变更|更改|新增|完成了', query)):
                return finish('specify_date')
        import scope_rules as coverage
        if coverage.UNCLEAR.search(query) or re.search(r'(?:我|我们)?这(?:一)?(?:单|批|份合同)(?:的|适用|里|中|按)', query):
            return finish('unclear_scope')
        # Narrow recovery only for otherwise unmatched single questions.
        # Ranking, the full catalogue and all original proof checks stay in force.
        recovered = None
        scope_text = query
        if not matches and request is None and route is None and not intents and not relative:
            import spoken
            recovered = spoken.resolve(query,keys)
            if recovered:
                matches = {recovered.key:'phrase'}
                scope_text = recovered.scope_text
        if not matches:
            return finish(request.problem if request else 'insufficient_match')
        # The role can be just the subject of a different requested fact.
        # Share this check across literal, phrase and spoken matches.
        import role_target
        target = role_target.resolve(query,keys,matches,request is None and route is None)
        if target:
            if not target.key:
                return finish('role_target_'+target.field)
            matches = {target.key:matches.get(target.key,'phrase')}
        required = 2 if re.search(r'两项|两者|分别|两个字段|\b2\s*项', query) else 1
        scopes = coverage.shared(scope_text,matches)
        if scopes:
            required = 1
        if required == 1 and len(matches) == 2 and re.search('和|与|以及|、', query):
            required = 2
        if request:
            # Constrained multi-part requests may expose only individually
            # supported context. No partial result is a confirmed answer.
            if required > request.count:
                return finish('missing_field')
            required = len(request.keys)
        if len(matches) != required:
            return finish('ambiguous_fields' if len(matches) > required else 'missing_field')
        if not set(matches).issubset({c['key'] for c in candidates}):
            return finish('incomplete_evidence')
        answers = []
        problems = []
        for key, match in matches.items():
            state = self.lookup(key, when)
            if state['result'] != 'confirmed':
                problems.append(state['result'])
                continue
            if target and not role_target.supported(target,state,when):
                problems.append('role_target_'+target.field)
                continue
            if recovered and not spoken.compatible(recovered,state):
                problems.append('incompatible_measure')
                continue
            if route is not None:
                issue = intent.applicable(self, route, key, state, when)
                if issue:
                    problems.append(issue)
                    continue
            if scopes:
                proved = [t for t in scopes if coverage.supported(self,state,t)]
                if len(proved)<len(scopes):
                    problems.append('scope_unverified')
                if not proved:
                    continue
            elif any(not coverage.supported(self,state,t) for t in coverage.required(scope_text,key,matches)):
                problems.append('scope_unverified')
                continue
            citations = [{k: row[k] for k in ('id','source','sha256','quote','from')}
                         for row in state['evidence']]
            check(citations, 'MISSING_EVIDENCE')
            answers.append(dict(key=key, match=match, value=state['value'],
                                unit=state['unit'], evidence=citations))
        if problems:
            result = finish(problems[0])
            if answers and (scopes or (len(matches)>1 and '分别' in query and all(k in query for k in matches))):
                result['verified_context'] = answers
                if scopes:
                    result['verified_scopes'] = proved
            return result
        if request and request.problem:
            return dict(finish(request.problem), verified_context=answers)
        return finish(answers=answers)

    def audit(self,claims):
        check(isinstance(claims,list) and 0<len(claims)<=60,'CLAIM_LIST_REQUIRED')
        output=[]
        for c in claims:
            check(isinstance(c,dict) and c.get('kind') in ('fact','unknown','inference','suggestion'),'BAD_CLAIM')
            if c['kind'] in ('inference','suggestion'):
                output.append(dict(kind=c['kind'],text=text(c['text'],400),status='manual_review'))
                continue
            check(set(c)==({'key','kind','at'} if c['kind']=='unknown' else {'key','kind','at','value','unit','id','sha256'}),'BAD_CLAIM_FIELDS')
            found=self.lookup(c['key'],c['at'])
            if c['kind']=='unknown':
                status='abstained' if found['result']!='confirmed' else 'unnecessary_abstention'
            else:
                ok=found['result']=='confirmed' and any(all(c[k]==r[k] for k in ('id','sha256','unit','value')) for r in found['evidence'])
                status='supported' if ok else 'unsupported'
            output.append(dict(key=c['key'],kind=c['kind'],status=status,reason=found['result'],
                               cite=[r['id'] for r in found['evidence']]))
        passed=all(x['status'] in ('supported','abstained') for x in output)
        return dict(result='PASS' if passed else 'REVIEW',claims=output,version=self.version or 'absent')

def execute(m,a):
    ledger=Ledger(m,a.project)
    if a.command=='ask':
        return ledger.ask(a.query,a.at)
    if a.command=='fact':
        result=ledger.lookup(a.key,a.at)
        check(ledger.files==m.gate()['files'],'SOURCE_CHANGED')
        return result
    check(a.input.is_file() and a.input.stat().st_size<=64000,'BAD_INPUT')
    obj=json.loads(a.input.read_bytes())
    if a.command=='verify':
        result=ledger.audit(obj)
        check(ledger.files==m.gate()['files'],'SOURCE_CHANGED')
        return result
    return ledger.add(obj,a.expected,a.task,a.evidence)
