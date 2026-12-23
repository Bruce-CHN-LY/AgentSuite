"""Local, deterministic task retrospectives. Never submits to a model or a memory writer."""
from pathlib import Path
from contextlib import contextmanager,closing
from collections import Counter
from datetime import datetime,timezone
import sqlite3,os,time,json,subprocess,re,hashlib,threading,unicodedata,difflib

ROOT=Path('@BASE@/system')
DATA=ROOT/'governance'
SOURCE=ROOT/'database/agents.db'
STORE=DATA/'reviews.db'
BIN=Path('@BASE@/app/bin')
LOCK=threading.RLock()
def now():return datetime.now(timezone.utc).isoformat(timespec='seconds')
def check(test,msg):
    if not test:raise ValueError(msg)
def safe(p):
    check(not any(x.is_symlink() for x in (p,*p.parents)),'路径异常')
    if p.exists():check(p.stat().st_uid==os.getuid() and not p.stat().st_mode&0o077,'数据目录或文件权限异常')
    return p
def db(path,ro=False):
    safe(path)
    c=sqlite3.connect(path.as_uri()+('?mode=ro' if ro else '?mode=rwc'),uri=True,timeout=6)
    c.row_factory=sqlite3.Row
    c.execute('pragma trusted_schema=off')
    if ro:c.execute('begin')
    return c
def rows(c,q,*p):return [dict(r) for r in c.execute(q,p)]
def enc(x):return json.dumps(x,ensure_ascii=False)
def boot():
    safe(DATA).mkdir(exist_ok=True,mode=0o700)
    with closing(db(STORE)) as c,c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY,v TEXT);
        CREATE TABLE IF NOT EXISTS drafts(project TEXT,task TEXT,rev INTEGER,category TEXT,summary TEXT,
           data TEXT,state TEXT,updated TEXT,card TEXT,PRIMARY KEY(project,task));
        CREATE TABLE IF NOT EXISTS reports(period TEXT,bucket TEXT,updated TEXT,data TEXT,PRIMARY KEY(period,bucket));
        """)
def put(c,k,v):c.execute('INSERT OR REPLACE INTO meta VALUES(?,?)',(k,enc(v)))
def get(c,k,default=None):
    x=c.execute('SELECT v FROM meta WHERE k=?',(k,)).fetchone()
    return json.loads(x[0]) if x else default
def tool(tool,*params):
    check(tool in ('agent-team','agent-experience','agent-memory','agent-dispatch'),'未知工具')
    p=subprocess.run([str(BIN/tool),*map(str,params)],capture_output=True,text=True,timeout=50,stdin=subprocess.DEVNULL)
    try:o=json.loads(p.stdout)
    except ValueError:raise ValueError('本机工具未返回有效结果，请检查服务权限')
    if p.returncode or o.get('errors'):
        reason=str(o.get('error',''))[:100]
        if tool in ('agent-experience','agent-memory'):
            reason=next((m for k,m in [('UNREGISTERED','请先登记对应项目的状态卡'),('SENSITIVE','含敏感内容或不安全字符'),('STALE','经验已更新，请刷新'),('TITLE_CONFLICT','标题冲突，请核对原卡'),('PROOF','请补充真实复验依据'),('LENGTH','字段为空、过长或含换行')] if k in reason),'记忆工具校验失败，未确认写入')
        raise ValueError(reason or '操作被拒绝，请核对版本与权限')
    return o

LABELS=dict(title='标题',domain='领域',tags='关键词',problem='问题',cause='原因',method='可复用做法',applies='适用条件',excludes='不适用条件',verify='验证方法')
def inventory(old):
    gate=tool('agent-memory','check')
    check(gate.get('result')=='SOURCE_READ_PASS','记忆库校验失败')
    meta=tool('agent-experience','list')['cards']
    prior={r['sha256']:r for r in old}
    cards=[]
    for item in meta:
        key=item['id']
        check(re.fullmatch('EXP-[a-f0-9]{16}',key),'经验编号异常')
        path='项目/shared-experience/经验/'+key+'.md'
        check(gate['files'].get(path)==item['sha256'],'记忆版本在巡检中发生变化')
        if item['sha256'] in prior:
            cards.append(prior[item['sha256']])
            continue
        x=tool('agent-memory','read',path,'--start',0,'--limit',4000)
        check(x['sha256']==item['sha256'],'经验已更新')
        front=x['text'].partition('## 验证与复用记录')[0]
        for field,label in LABELS.items():
            if field=='title':continue
            m=re.search(r'^- '+label+'：(.+)$',front,re.M)
            check(m,'无法解析共享经验')
            item[field]=m[1]
        # Read only this card, retain date of the latest event, never its private trace.
        tail=x['text']
        while x.get('next_offset') is not None:
            x=tool('agent-memory','read',path,'--start',x['next_offset'],'--limit',4000)
            check(x['sha256']==item['sha256'],'卡片已改变')
            tail=(tail+x['text'])[-8000:]
        dates=re.findall(r'"at":\s*"(\d{4}-\d\d-\d\d)',tail)
        item['last']=dates[-1] if dates else ''
        cards.append(item)
    registered=[p.split('/')[1] for p in gate['files'] if re.fullmatch(r'项目/[a-z0-9_-]+/状态.md',p) and not p.split('/')[1].endswith('-personal') and p not in ('项目/personal/状态.md','项目/shared-experience/状态.md')]
    return cards,registered

def normalize(s):return re.sub(r'\W','',unicodedata.normalize('NFKC',s).casefold())
def similar(a,b):
    x,y=normalize(a),normalize(b)
    return bool(x and y and difflib.SequenceMatcher(None,x,y,autojunk=False).ratio()>=0.80)
def inspect_cards(cards):
    notes=[]
    cutoff=time.time()-90*86400
    for i,x in enumerate(cards):
        if x['state']=='已失效':continue
        def flag(kind,why,y=None):
            notes.append(dict(kind=kind,id=x['id'],title=x['title'],other=y['id'] if y else '',why=why))
        if x['state'] in ('待验证','待复核'):flag(x['state'],'补充独立验证证据后再判断')
        if x['last'] and datetime.fromisoformat(x['last']).replace(tzinfo=timezone.utc).timestamp()<cutoff:
            flag('时效检查','超过 90 天没有新记录，请核对版本与适用范围')
        for y in cards[:i]:
            if y['state']=='已失效':continue
            if similar(x['title'],y['title']) or similar(x['problem'],y['problem']):
                same=similar(x['method'],y['method'])
                flag('疑似重复' if same else '差异待核对','与「'+y['title']+'」问题或标题相似，'+('做法也相近' if same else '做法不同，请比较前提'),y)
    return notes

def snippet(s,n=180):
    """Do not copy paths, web addresses, task identities or pasted credentials into suggestions."""
    s=' '.join(str(s).split())
    if re.search(r'(?i)https?://|www\.|@|[/\\]|密钥|密码|口令|token|bearer|sk-|ghp_|private key|\d{7}|(?:\d{1,3}\.){3}\d|\w+\.(?:com|cn|net|org)\b|[<>]|\x60',s):return ''
    return s[:n]

def retrospective(r,ev,failures,role):
    count=Counter(e['action'] for e in ev)
    rejected=count['reject']
    blocked=count['block']
    done=r['state']=='done'
    if not(done or rejected or blocked or failures or r['state']=='blocked'):return
    facts=[]
    if rejected:facts.append(f'退回 {rejected} 次')
    if blocked:facts.append(f'主动报告阻塞 {blocked} 次')
    if failures:facts.append(f'执行出错或中断 {failures} 次')
    if count['submit']:facts.append(f'提交 {count["submit"]} 次')
    facts.append('已通过验收' if done else '尚未通过验收')
    latest={}
    for e in ev:
        if e['action'] in ('reject','block','resume','approve','submit'):
            d=json.loads(e['detail'])
            latest[e['action']]=snippet(d.get('note') or d.get('evidence',''))
    cause=latest.get('reject') or latest.get('block') or ''
    method=latest.get('resume') or ''
    tip=('先复现退回问题，把对应条件加到提交前的检查中。' if rejected else
         '核对阻塞时缺少的输入与恢复条件，确认下一次是否能提前检查。' if blocked else
         '区分进程异常和方法失效，不能把调用失败算作经验反例。' if failures else
         '比较验收标准与实际证据，判断哪些步骤可以用于其他项目。')
    cat='整改通过' if done and (rejected+blocked+failures) else '验收通过' if done else '异常跟进'
    return cat,'，'.join(facts),dict(reason=cause,recovery=method,evidence=latest.get('submit',''),
          verdict=latest.get('approve',''),advice=tip,domain=role,verify=snippet(r['acceptance']),goal=snippet(r['title'],76),
          rejects=rejected,blocks=blocked,failures=failures)
def reports(c,s,cards,alerts):
    today=datetime.now().astimezone()
    for label,bucket,days in [('day',today.strftime('%Y-%m-%d'),1),('week',today.strftime('%G-W%V'),7),('month',today.strftime('%Y-%m'),30)]:
        cutoff=datetime.fromtimestamp(time.time()-days*86400,timezone.utc).isoformat()
        stats=Counter(x[0] for x in s.execute('SELECT action FROM events WHERE created>=?',(cutoff,)))
        errors=s.execute("SELECT count(*) FROM dispatch_runs WHERE started>=? AND outcome IN ('error','expired')",(time.time()-days*86400,)).fetchone()[0]
        if days==30:
            repeated=rows(s,"""SELECT project,role,action,count(*) AS total,count(distinct task) AS tasks FROM
              (SELECT e.project,t.assignee AS role,e.task,e.action FROM events e JOIN tasks t
               ON e.task=t.id AND e.project=t.project WHERE e.created>=? AND e.action IN ('block','reject')
               UNION ALL SELECT j.project,u.role,j.task,u.outcome FROM dispatch_runs u JOIN dispatch_jobs j ON j.id=u.job
               WHERE u.started>=? AND u.outcome IN ('error','expired'))
              WHERE project NOT LIKE '%-personal' AND project NOT IN ('personal','shared-experience')
              GROUP BY project,role,action HAVING count(*)>=2 ORDER BY total DESC,project,role""",cutoff,time.time()-30*86400)
            put(c,'repeated',repeated)
        result=dict(days=days,approved=stats['approve'],rejected=stats['reject'],blocked=stats['block'],errors=errors,
            open=c.execute("SELECT count(*) FROM drafts WHERE state='open'").fetchone()[0],flags=len(alerts),
            verified=sum(x['state']=='已验证' for x in cards),success=sum(x['successes'] for x in cards),failure=sum(x['failures'] for x in cards))
        c.execute('INSERT OR REPLACE INTO reports VALUES(?,?,?,?)',(label,bucket,now(),enc(result)))

def scan(force=False):
    with LOCK,closing(db(STORE)) as c, c:
        old=get(c,'cards',[])
        if force or time.time()-get(c,'checked',0)>900:
            try:
                cards,reg=inventory(old)
                put(c,'cards',cards)
                put(c,'registered',reg)
                put(c,'memory_error',False)
                put(c,'checked',time.time())
            except Exception:
                put(c,'memory_error',True)
                put(c,'checked',0)
                put(c,'cards',[])
                put(c,'registered',[])
        cards=get(c,'cards',[])
        alerts=inspect_cards(cards)
        put(c,'alerts',alerts)
        with closing(db(SOURCE,True)) as s:
            roles=dict(s.execute('SELECT role,name FROM roles'))
            tasks=rows(s,"""SELECT t.* FROM tasks t LEFT JOIN dispatch_jobs j ON t.project=j.project AND t.id=j.task
                WHERE t.project NOT LIKE '%-personal' AND t.project NOT IN ('personal','shared-experience') AND (t.state IN ('done','blocked') OR j.id IS NOT NULL OR EXISTS
                (SELECT 1 FROM events e WHERE e.project=t.project AND e.task=t.id AND e.action IN ('reject','block'))) GROUP BY t.project,t.id""")
            for r in tasks:
                key=(r['project'],r['id'])
                prior=c.execute('SELECT * FROM drafts WHERE project=? AND task=?',key).fetchone()
                if prior and prior['rev']==r['rev']:continue
                ev=rows(s,'SELECT action,detail FROM events WHERE project=? AND task=? ORDER BY id',*key)
                failures=s.execute("""SELECT count(*) FROM dispatch_runs u JOIN dispatch_jobs j ON j.id=u.job
                        WHERE j.project=? AND j.task=? AND u.outcome IN ('error','expired')""",key).fetchone()[0]
                entry=retrospective(r,ev,failures,roles[r['assignee']])
                if not entry:continue
                cat,summary,details=entry
                state='recorded' if prior and prior['card'] else 'open'
                c.execute('INSERT OR REPLACE INTO drafts VALUES(?,?,?,?,?,?,?,?,?)',(*key,r['rev'],cat,summary,enc(details),state,r['updated'],prior['card'] if prior else ''))
            reports(c,s,cards,alerts)
        put(c,'last_scan',now())
        put(c,'scan_error',False)

def digest():
    with closing(db(STORE,True)) as c:
        data={k:json.loads(v) for k,v in c.execute('SELECT k,v FROM meta')}
        drafts=rows(c,'SELECT * FROM drafts ORDER BY updated DESC')
        for r in drafts:r['data']=json.loads(r['data'])
        data['drafts']=drafts
        data['reports']=[dict(r,data=json.loads(r['data'])) for r in rows(c,'SELECT * FROM reports ORDER BY updated DESC,period LIMIT 60')]
        return data

def mark_scan_error():
    with closing(db(STORE)) as c,c:
        put(c,'scan_error',True)
def loop():
    while True:
        try:scan()
        except Exception:
            try:mark_scan_error()
            except Exception:pass
        time.sleep(60)
