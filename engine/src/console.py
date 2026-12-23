import sys,os
from pathlib import Path
APP=Path(__file__).resolve().parent
sys.path.insert(0,str(APP))
from govern import *
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from http.cookies import SimpleCookie
import secrets,webbrowser,tempfile,urllib.request,uuid,signal,shutil

HOST='127.0.0.1'
PORT=18668
ORIGIN=f'http://{HOST}:{PORT}'
ADDR=f'{HOST}:{PORT}'
COOKIE='local_console_12'
SESSIONS={}
PRIVATE={'personal','shared-experience'}
def ident(k):
    check(isinstance(k,str) and re.fullmatch('[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}',k) and k not in PRIVATE and not k.endswith('-personal'),'项目或任务代号不正确')
    return k
def flat(x,n=800):
    check(isinstance(x,str) and x.isprintable() and 0<len(x.strip())<=n,'请填写完整的单行内容')
    return x.strip()
def integer(k):
    check(type(k)==int and k>0,'编号或版本无效')
    return str(k)

def snapshot():
    with closing(db(SOURCE,True)) as c:
        roles=dict(c.execute('SELECT * FROM roles'))
        profiles={r[0]:dict(json.loads(r[2]),rev=r[1]) for r in c.execute('SELECT role,rev,body FROM profiles p WHERE rev=(SELECT max(rev) FROM profiles WHERE role=p.role)')}
        leases=rows(c,'SELECT project,task,role,owner,label,expires FROM leases WHERE released IS NULL AND expires>? ORDER BY expires',int(time.time()))
        settings=rows(c,'SELECT paused,last_poll FROM dispatch_settings')[0]
        tasks=rows(c,"""SELECT project,id,title,assignee,reviewer,priority,state,rev,updated FROM tasks
                       WHERE project NOT LIKE '%-personal' AND project NOT IN ('personal','shared-experience') ORDER BY updated DESC""")
        edges=rows(c,'SELECT * FROM edges')
        lookup={(t['project'],t['id']):t for t in tasks}
        for t in tasks:t['deps']=[]
        for e in edges:
            t=lookup.get((e['project'],e['task']))
            if t:t['deps'].append(e['prerequisite'])
        jobs=rows(c,"""SELECT id,project,task,role,mode,state,attempts,budget,timeout,escalations,note,updated FROM dispatch_jobs ORDER BY updated DESC""")
        runs=rows(c,"""SELECT j.project,j.task,u.role,u.started,u.ended,u.outcome FROM dispatch_runs u JOIN dispatch_jobs j ON j.id=u.job WHERE u.started>? ORDER BY started DESC""",int(time.time())-86400)
        messages=rows(c,"""SELECT id,project,sender,receiver,kind,priority,task,created,ack_at FROM messages WHERE project NOT LIKE '%-personal' AND project NOT IN ('personal','shared-experience') ORDER BY id DESC""")
    return dict(profiles=profiles,leases=leases,roles=roles,settings=settings,tasks=tasks,jobs=jobs,runs=runs,messages=messages,gov=digest(),now=now())
def action(a):
    kind=a['op']
    if kind=='data':return snapshot()
    if kind=='role-history':
        return tool('agent-team','role-history',flat(a['key'],7))
    if kind=='role-set':
        check(a.get('confirmed') is True and type(a['rev'])==int and a['rev']>=0,'需确认角色配置')
        key=flat(a['key'],7)
        check(re.fullmatch('A[0-9]{2,6}',key),'请填写 A09 形式的编号')
        with LOCK, tempfile.TemporaryDirectory(dir=DATA) as td:
            f=Path(td)/'role.json'
            f.write_text(enc(a['config']))
            return tool('agent-team','--worker','console','-a','A00','role-set',key,'--rev',a['rev'],'--input',f)
    if kind=='scan':
        scan(True)
        return {'ok':True}
    if kind in ('pause','resume'):
        check(a.get('confirmed') is True,'请确认调度范围')
        return tool('agent-dispatch',kind)
    if kind=='audit':
        check(a.get('confirmed') is True,'需要明确确认')
        check(a['outcome'] in ('verify','suspend','retire'),'无效状态')
        key=flat(a['id'])
        check(re.fullmatch('EXP-[0-9a-f]{16}',key),'卡片编号异常')
        with LOCK:
            r=tool('agent-experience','review',key,a['outcome'],'--project','shared-experience','--task','audit-'+uuid.uuid4().hex[:16],
                   '--expected',flat(a['sha256']),'--evidence',flat(a['proof'],240))
            scan(True)
        return {'result':r['result'],'state':r['state']}
    p=ident(a['project'])
    if kind=='message':
        with closing(db(SOURCE,True)) as c:
            r=rows(c,'SELECT * FROM messages WHERE project=? AND id=?',p,integer(a['id']))
            check(r,'消息不存在')
            return r[0]
    if kind in ('cancel','resolve'):
        check(a.get('confirmed') is True,'请确认变更')
        return tool('agent-dispatch','-p',p,kind,integer(a['id']),'--note',flat(a['note'],440))
    k=ident(a['id'])
    teamargs=['-p',p,'-a','A00']
    if kind=='detail':
        data=tool('agent-team',*teamargs,'show',k)
        data['history']=tool('agent-team',*teamargs,'history',k,'--limit','30')['events']
        return data
    if kind=='add':
        check(isinstance(a['deps'],list) and len(a['deps'])<=100,'依赖格式不正确')
        return tool('agent-team',*teamargs,'add',k,'--to',flat(a['role']),'--reviewer',flat(a['reviewer']),
          '--title',flat(a['title'],160),'--scope',flat(a['scope']),'--acceptance',flat(a['acceptance']),
          '--priority',integer(a['priority']),'--depends',*[ident(q) for q in a['deps']])
    if kind in ('dismiss','reopen','record'):
        with LOCK,closing(db(STORE)) as c,c:
            old=c.execute('SELECT * FROM drafts WHERE project=? AND task=?',(p,k)).fetchone()
            check(old and old['rev']==a['rev'] and not old['card'],'复盘已更新，请刷新')
            state='dismissed' if kind=='dismiss' else 'open'
            key=''
            if kind=='record':
                check(old['state']=='open' and a.get('confirmed') is True,'请核对脱敏状态')
                check(p in get(c,'registered',[]) and not get(c,'memory_error',False),'项目未登记或记忆校验未通过')
                with closing(db(SOURCE,True)) as s:
                    check(s.execute("SELECT 1 FROM tasks WHERE project=? AND id=? AND rev=? AND state='done'",(p,k,old['rev'])).fetchone(),'仅可从当前已验收任务提炼共享卡')
                check(set(a['card'])==set(LABELS),'缺少经验字段')
                card={n:flat(v,80 if n in ('title','domain','tags') else 240) for n,v in a['card'].items()}
                with tempfile.TemporaryDirectory(dir=DATA) as td:
                    f=Path(td)/'card.json'
                    f.write_text(enc(card))
                    tid=hashlib.sha256(enc([p,k,old['rev']]).encode()).hexdigest()[:18]
                    out=tool('agent-experience','record','--project',p,'--task','retro-'+tid,'--input',str(f),'--evidence',flat(a['proof'],240))
                    key=out['id']
                    state='recorded'
            c.execute('UPDATE drafts SET state=?,card=? WHERE project=? AND task=?',(state,key,p,k))
        scan(kind=='record')
        return {'ok':True,'card':key}
    raise ValueError('该操作不可用')

def ticket():
    value=secrets.token_urlsafe(32)
    with closing(db(STORE)) as c,c:
        put(c,'_ticket',[hashlib.sha256(value.encode()).hexdigest(),time.time()+90])
    return value
def login(s):
    with LOCK,closing(db(STORE)) as c,c:
        v,ts=get(c,'_ticket',['',0])
        check(ts>=time.time() and secrets.compare_digest(hashlib.sha256(s.encode()).hexdigest(),v),'打开凭证已过期，请从本机重新打开')
        c.execute("DELETE FROM meta WHERE k='_ticket'")
        session=secrets.token_urlsafe(32)
        for k in list(SESSIONS):
            if SESSIONS[k]<time.time():del SESSIONS[k]
        SESSIONS[session]=time.time()+604800
        return session
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def respond(self,status,data,ctype='application/json; charset=utf-8',cookie=None):
        body=data if isinstance(data,bytes) else enc(data).encode()
        self.send_response(status)
        self.send_header('Content-Type',ctype)
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' data:")
        if cookie:self.send_header('Set-Cookie',COOKIE+'='+cookie+'; Path=/; HttpOnly; SameSite=Strict; Max-Age=604800')
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        if self.headers.get('Host')!=ADDR:return self.respond(403,{})
        files={'/':('index.html','text/html'),'/app.js':('app.js','text/javascript'),'/app.css':('app.css','text/css'),'/mark.svg':('mark.svg','image/svg+xml')}
        if self.path not in files:return self.respond(404,{})
        name,typ=files[self.path]
        self.respond(200,(APP/name).read_bytes(),typ+'; charset=utf-8')
    def do_POST(self):
        h=self.headers
        if self.path!='/api' or h.get('Host')!=ADDR or h.get('Origin')!=ORIGIN or h.get('X-Console')!='1' or h.get_content_type()!='application/json':
            return self.respond(403,{})
        try:
            n=int(h.get('Content-Length',0))
            check(0<n<=50000,'请求大小不符')
            a=json.loads(self.rfile.read(n))
            if a['op']=='login':
                session=login(a['ticket'])
                return self.respond(200,{'ok':True},cookie=session)
            jar=SimpleCookie(h.get('Cookie',''))
            if COOKIE not in jar or SESSIONS.get(jar[COOKIE].value,0)<time.time():return self.respond(401,{'error':'请从本机启动器打开'})
            result=action(a)
            if a['op']=='data':result['gov'].pop('_ticket',None)
            self.respond(200,result)
        except (ValueError,KeyError,TypeError,AttributeError) as exc:
            self.respond(400,{'error':str(exc)[:180] if isinstance(exc,ValueError) else '请求字段有误'})
        except (BrokenPipeError,ConnectionResetError):pass
        except Exception:self.respond(500,{'error':'本机服务暂时不可用，请检查服务状态后重试'})
    def setup(self):
        super().setup()
        self.connection.settimeout(12)
class Server(ThreadingHTTPServer):
    allow_reuse_address=True
def main():
    os.umask(0o077)
    op=sys.argv[1] if len(sys.argv)==2 else 'help'
    if op=='serve':
        boot()
        with Server((HOST,PORT),Handler) as server:
            threading.Thread(target=loop,daemon=True).start()
            server.serve_forever()
    elif op=='open':
        # A one-time fragment never appears in the local HTTP request or the server logs.
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(ORIGIN+'/',timeout=5) as r:
            check(r.status==200,'本地控制台没有启动')
        subprocess.run(['/usr/bin/open',ORIGIN+'/#'+ticket()],check=True)
    elif op=='status':
        data=digest()
        print(enc({k:data.get(k) for k in ('last_scan','scan_error','memory_error','checked')}))
    elif op=='scan':
        boot()
        scan(True)
        print('ok')
    else:print('agent-console open | status | scan | serve')
if __name__=='__main__':main()
