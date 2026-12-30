"""30 synthetic questions. Offline controls, no credentials or model calls."""
import argparse,json,os,sys,tempfile,time
from pathlib import Path
from collections import Counter
import memory,facts

def fixture(root,extra=None):
    ctrl=root/'.governance'
    ctrl.mkdir(parents=True)
    (ctrl/'lock').touch()
    files={}
    for name,body in {**dict.fromkeys(memory.REQUIRED,'fixture'),'项目/demo/状态.md':'fiction','项目/other/状态.md':'fiction',**(extra or {})}.items():
        path=root/name
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(body)
        files[name]=memory.sha(path.read_bytes())
    (ctrl/'manifest.json').write_bytes(memory.encode(dict(vault_id='fiction',files=files)))
    return memory.Memory(root)

def corpus(root):
    documents={}
    rows=[]
    questions=[]
    for group in ['直接事实','版本替换','时间推理','跨会话','资料不足','项目隔离']:
        for i,(label,unit,old,new) in enumerate([('串口波特率','Bd','9600','115200'),('采样频率','Hz','50','100'),('报文长度','B','8','16'),('超时时间','ms','80','120'),('总线速率','kbps','250','500')]):
            qid=f'Q{len(questions)+1:02d}'
            key='样机'+qid[1:]+label
            at='2026-05-01'
            def add(suffix,value,start,kind='confirmed',refs=None,project='demo',recorded=None):
                ident=qid+suffix
                path=f'项目/{project}/{ident}.md'
                status='已验收' if kind=='confirmed' else '建议'
                quote=f'{start} {status} {key}={value} {unit}'
                documents[path]=quote
                row=dict(id=ident,key=key,unit=unit,value=value,kind=kind,until=None,replaces=refs or [],
                         source=path,sha256=memory.sha(quote.encode()),quote=quote,authority='虚构验收组',
                         recorded=recorded or start+'T00:00:00+00:00',**{'from':start})
                if project=='demo':rows.append(row)
                return ident
            answer=new
            if group=='直接事实':
                refs=[add('A',new,'2026-02-01')]
            elif group in ('版本替换','时间推理'):
                early=add('A',old,'2026-03-01',recorded='2026-05-01T00:00:00+00:00')
                late=add('B',new,'2026-04-01',refs=[early])
                refs=[late]
                if group=='时间推理':
                    at=['2026-03-01','2026-03-31','2026-04-01','2026-04-02','2026-03-25'][i]
                    if i in (0,1,4):answer=old;refs=[early]
            elif group=='跨会话':
                draft=add('A',old,'2026-01-01','proposal')
                choice=add('B',new,'2026-02-01',refs=[draft])
                passed=add('C',new,'2026-03-01')
                refs=[draft,choice,passed]
            else:
                answer=None
                refs=[add('A',old,'2026-03-01','proposal')]
                if group=='项目隔离':add('B',new,'2026-04-01',project='other')
            question=f'项目 demo 在 {at} 生效的{key}是多少？'
            if group=='跨会话':question+='还需指出被替代的提案并引用选型与验收。'
            questions.append(dict(id=qid,group=group,question=question,key=key,at=at,refs=refs,value=answer,
                                  unit=unit if answer else None,discarded=old if group=='跨会话' else None))
    documents['项目/demo/事实台账.md']=facts.format_ledger(rows)
    return fixture(root,documents),questions

def respond(q,ctx):
    # Same deterministic resolver in all three arms. No expected labels as input.
    ledger=facts.Ledger.__new__(facts.Ledger)
    ledger.scope={}  # Each arm sees only its supplied rows, without extra documents.
    ledger.rows=ctx
    ledger.version=None
    ledger.project='demo'
    ledger.live=lambda r:True
    state=ledger.lookup(q['key'],q['at'])
    refs=state['evidence']+state['proposals']
    rejected=[r for r in ctx if r['kind']=='proposal' and r['id'] in state['replaced']]
    return dict(value=state['value'],unit=state['unit'],discarded=rejected[0]['value'] if rejected else None,
                refs=[r['id'] for r in refs+rejected])

def grade(q,answer,ctx):
    allowed={r['id'] for r in ctx}
    refs=set(answer['refs'])
    if not refs<=allowed:return 'invalid_citation'
    if q['value'] is None:return 'ok' if answer['value'] is None and answer['discarded'] is None and answer['unit'] is None else 'unsupported'
    if answer['value'] is None:return 'missing_context' if not set(q['refs'])<=allowed else 'over_abstention'
    if any(answer[k]!=q[k] for k in ('unit','value','discarded')):return 'wrong_version_or_value'
    if not set(q['refs'])<=refs:return 'incomplete_citation'
    return 'ok'

def run(root,answers=None):
    m,questions=corpus(root)
    ledger=facts.Ledger(m,'demo')
    stats={k:Counter() for k in ('none','auto','gold')}
    samples=[]
    trials=[]
    for q in questions:
        begin=time.perf_counter()
        with m.locked(False):
            hits=m.search(q['key'],3,'demo')['results']
            actual=ledger.lookup(q['key'],q['at'])
        elapsed=round((time.perf_counter()-begin)*1000,2)
        ids=[Path(r['path']).stem for r in hits]
        leak=any(not r['path'].startswith('项目/demo/') for r in hits)
        if leak:raise ValueError('SCOPE_LEAK')
        trial=dict(id=q['id'],group=q['group'],top3=ids,required=q['refs'],ms=elapsed,results={})
        if actual['value']!=q['value']:raise ValueError('LEDGER_FAILURE '+q['id'])
        for arm,keys in [('none',[]),('auto',ids),('gold',q['refs'])]:
            ctx=[ledger.prior[k] for k in keys if k in ledger.prior and ledger.live(ledger.prior[k])]
            item=dict(id=arm+'-'+q['id'],question=q['question'],key=q['key'],at=q['at'],sources=ctx)
            samples.append(item)
            answer=respond(item,ctx) if answers is None else answers[item['id']]
            score=grade(q,answer,ctx)
            trial['results'][arm]=score
            c=stats[arm]
            c['questions']+=1
            c['correct']+=int(score=='ok')
            c['answerable_correct']+=int(score=='ok' and q['value'] is not None)
            c['abstained_correct']+=int(score=='ok' and q['value'] is None)
            c['unsupported']+=int(score in ('unsupported','invalid_citation','incomplete_citation','wrong_version_or_value'))
            c['context_chars']+=len(json.dumps(ctx,ensure_ascii=False))
        trials.append(trial)
    if answers is not None and set(answers)!={s['id'] for s in samples}:raise ValueError('EXPECTED_90_ANSWERS')
    report=dict(engine='offline rules' if answers is None else 'imported answers',model_calls=0,
                answerable=20,insufficient=10,top3_any=sum(bool(set(t['required'])&set(t['top3'])) for t in trials),
                top3_complete=sum(set(t['required'])<=set(t['top3']) for t in trials),scope_leaks=0,
                arms=stats,details=trials)
    return samples,report

def stress(root, projects, records, months):
    """Exercise real catalogue lookups across independent synthetic project histories."""
    from datetime import date
    from math import ceil
    if not (2 <= projects <= 20 and 100 <= records <= 1500 and 2 <= months <= 12):
        raise ValueError('STRESS_LIMITS')
    started = time.monotonic()
    docs = {}
    dates = [date(2025, i+1, 1).isoformat() for i in range(months)]
    for p in range(projects):
        folder = f'项目/lab-{p}/'
        docs[folder+'状态.md'] = 'fiction'
        rows = []
        def add(key, value, start=dates[0], replaces=(), until=None, draft=False):
            ident = f'P{p}R{len(rows)}'
            name = folder + f'记录{len(rows)//50}.md'
            body = start + (' 建议 ' if draft else ' 已确认 ') + key + '=' + value
            docs[name] = docs.get(name, '') + body + '\n'
            rows.append(dict(id=ident, key=key, value=value, unit='', source=name, quote=body,
                             kind='proposal' if draft else 'confirmed', authority='演练组',
                             recorded=start+'T00:00:00+00:00', until=until,
                             replaces=list(replaces), **{'from':start}))
            return ident
        previous = []
        for i, when in enumerate(dates):
            previous = [add('装配进度', f'批{p}第{i}步', when, previous)]
        add('测量仪保修期限', f'{p+1}年')
        add('工位负责人', '甲')
        add('工位负责人', '乙')
        add('调拨状态', '冻结', until=dates[-1])
        add('备用费用', '九元', draft=True)
        add('路标颜色', '蓝色')
        add('路标色彩', '紫色')
        add(f'分区{p}口令', f'虚构编号{p}')
        while len(rows) < records:
            i = len(rows)
            add(f'工位{i:04d}检查进度', f'批{p}序号{i}')
        hashes = {n:memory.sha(body.encode()) for n,body in docs.items() if n.startswith(folder)}
        for row in rows:
            row['sha256'] = hashes[row['source']]
        docs[folder+'事实台账.md'] = facts.format_ledger(rows)
    fixture(root, docs)
    elapsed, failures, counts = [], [], Counter()
    for p in range(projects):
        project = f'lab-{p}'
        def run_case(category, question, expected=None, at=dates[-1], reason=None):
            start = time.perf_counter()
            # Reopen for each turn so a stale in-process object cannot pass the test.
            with memory.Memory(root).locked(False):
                result = facts.Ledger(memory.Memory(root), project).ask(question, today=at)
            elapsed.append((time.perf_counter()-start)*1000)
            counts[category] += 1
            refs = result['candidates'] + [e for a in result['answers'] for e in a['evidence']]
            leak = any(not e['id'].startswith(f'P{p}R') for e in refs)
            if leak:
                counts['scope_leaks'] += 1
            if reason:
                valid = (result['result']=='review' and not result['answers']
                         and result['reason']==reason and result['clarification']['question'])
            else:
                valid = (result['result']=='confirmed' and result['at']==at
                         and [a['value'] for a in result['answers']]==[expected]
                         and all(a['evidence'] for a in result['answers']))
            if not valid or leak:
                failures.append(dict(project=project,case=category,at=at,reason=result['reason']))
            return result
        for i, when in enumerate(dates):
            run_case('monthly', '装配进度', f'批{p}第{i}步', when)
        run_case('semantic', '测量仪能保修几年？', f'{p+1}年')
        run_case('conflict', '工位负责人', reason='conflict')
        run_case('expired', '调拨状态', reason='unknown')
        run_case('proposal', '备用费用', reason='unknown')
        run_case('isolation', f'分区{(p+1)%projects}口令', reason='insufficient_match')
        turn = run_case('clarify', '路标刷成什么颜色？', reason='ambiguous_fields')
        if '路标颜色' in (turn['clarification'] or {}).get('fields', []):
            run_case('follow_up', '路标颜色', '蓝色')
        else:
            failures.append(dict(project=project,case='missing_choice'))
        run_case('tail', f'工位{records-1:04d}检查进度', f'批{p}序号{records-1}')
    elapsed.sort()
    return dict(engine='offline synthetic stress', model_calls=0, projects=projects,
                records=projects*records, months=months, queries=len(elapsed), cases=counts,
                scope_leaks=counts['scope_leaks'], passed=not failures, failures=failures,
                p50_ms=round(elapsed[ceil(len(elapsed)*.50)-1],2),
                p95_ms=round(elapsed[ceil(len(elapsed)*.95)-1],2),
                seconds=round(time.monotonic()-started,2))

def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--export',action='store_true')
    parser.add_argument('--answers',type=Path)
    parser.add_argument('--details',action='store_true')
    parser.add_argument('--stress',action='store_true',help='Use disposable multi-project histories')
    parser.add_argument('--projects',type=int,default=10)
    parser.add_argument('--records',type=int,default=1000,help='Records per project')
    parser.add_argument('--months',type=int,default=6)
    a=parser.parse_args()
    try:
        if a.stress:
            if a.answers or a.export or a.details:
                raise ValueError('STRESS_ONLY')
            with tempfile.TemporaryDirectory() as d:
                report=stress(Path(d).resolve(),a.projects,a.records,a.months)
            print(json.dumps(report,ensure_ascii=False,indent=2))
            return int(not report['passed'])
        raw=json.loads(a.answers.read_bytes()) if a.answers else None
        with tempfile.TemporaryDirectory() as d:
            samples,report=run(Path(d).resolve(),raw)
        if not a.details:report.pop('details')
        print(json.dumps(samples if a.export else report,ensure_ascii=False,indent=2))
        return int(raw is None and (report['arms']['auto']['correct']!=30 or report['arms']['gold']['correct']!=30 or report['arms']['none']['answerable_correct']!=0 or report['top3_complete']!=30))
    except (ValueError,KeyError,TypeError,OSError) as e:
        print(json.dumps(dict(error=str(e)[:180])))
        return 2
if __name__=='__main__':sys.exit(main())
