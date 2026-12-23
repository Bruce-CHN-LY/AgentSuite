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

def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--export',action='store_true')
    parser.add_argument('--answers',type=Path)
    parser.add_argument('--details',action='store_true')
    a=parser.parse_args()
    try:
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
