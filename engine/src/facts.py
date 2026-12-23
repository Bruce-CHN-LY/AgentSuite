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
        elif facts:state='confirmed'
        return dict(result=state,project=self.project,key=key,at=date,version=self.version or 'absent',
                    value=facts[0]['value'] if state=='confirmed' else None,
                    unit=facts[0]['unit'] if state=='confirmed' else None,
                    evidence=[r for r in facts if r['id'] not in stale],
                    proposals=[r for r in active if r['kind']=='proposal' and r['id'] not in stale],stale=stale,
                    replaced=sorted(replaced))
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
