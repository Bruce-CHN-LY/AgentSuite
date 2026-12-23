
'use strict';
const $=id=>document.getElementById(id), root=$('root'), modal=$('panel');
const h=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const path={
home:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
team:'M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M13 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0M22 21v-2q0-3-4-4M17 3q6 4 0 8',
task:'M9 4H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2h-4M9 2h6v5H9zM8 14l3 3 5-6',
mail:'M2 5h20v14H2zM2 6l10 7 10-7',clock:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 6v6l4 2',
run:'M2 12h5l3-8 4 16 3-8h5',retro:'M4 9a9 9 0 1 1 0 7M4 3v6h6M12 7v5l4 2',
book:'M12 6Q7 3 2 5v15q5-2 10 1 5-3 10-1V5q-5-2-10 1v15',
next:'M9 5l7 7-7 7',refresh:'M20 4v6h-6M20 10A8.3 8.3 0 1 0 19 17',plus:'M5 12h14M12 5v14',
close:'M6 6l12 12M18 6 6 18',menu:'M3 6h18M3 12h18M3 18h18',folder:'M3 5h7l2 3h9v12H3z',
cpu:'M5 5h14v14H5zM9 9h6v6H9zM9 2v3M15 2v3M9 19v3M15 19v3M2 9h3M2 15h3M19 9h3M19 15h3',
chip:'M4 4h16v16H4zM7 9l3 3-3 3M12 15h4',code:'M8 6l-6 6 6 6M16 6l6 6-6 6M14 3l-4 18',
pen:'M12 3l9 9-7 9-10-2L2 9zM4 19l6-6M13 11a2 2 0 1 1-4 0 2 2 0 1 1 4 0M8 5l11 11',
chart:'M3 20h18M5 16V9M12 16V4M19 16v-6',server:'M3 4h18v6H3zM3 14h18v6H3zM6 7h1M6 17h1',
check:'M12 2l9 4v6q0 6-9 10-9-4-9-10V6zM8 12l3 3 5-6',hub:'M12 2 2 7l10 5 10-5zM2 12l10 5 10-5M2 17l10 5 10-5',
pause:'M8 5v14M16 5v14',play:'M6 4l14 8-14 8z',box:'M2 14l4-10h12l4 10v6H2zM2 14h6l2 3h4l2-3h6',
arrow:'M4 12h16M14 6l6 6-6 6',alert:'M12 3 2 21h20zM12 9v5M12 17h.1',help:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 5 2l-2 2v1M12 17h.01'
};
const ic=(k,n=18)=>`<svg width="${n}" height="${n}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${path[k]||path.box}"/></svg>`;
const names={home:'运行总览',team:'角色与分工',task:'任务看板',mail:'消息中心',run:'自动调度',retro:'复盘队列',book:'经验治理'};
const states={ready:'可领取',running:'执行中',blocked:'阻塞',waiting:'等待依赖',review:'待验收',done:'已完成',queued:'已排队',submitted:'已送审',human:'等你判断',consult:'等待答复',help:'待 A00 判断',deciding:'判断中',released:'已交还',advised:'已答复',cancelled:'已撤回',stale:'授权失效',open:'待整理',dismissed:'已略过',recorded:'已入库'};
const events={created:'任务创建',claim:'领取',dispatch_claim:'调度领取',approve:'验收通过',reject:'退回',unlocked:'依赖解除',assign:'改派',block:'报告阻塞',resume:'恢复',progress:'进展',release:'释放',submit:'提交验收',ack:'确认收件',send:'已发送',deps:'更新依赖'};
const colors=[['#3956df','#eaf0ff'],['#01886e','#e1f6ef'],['#b66c12','#fff1d9'],['#8454c2','#f1eafe'],['#c55383','#fcebf3'],['#137cb6','#e5f4fe']];
const roleIC=['hub','cpu','chip','code','pen','chart','server','check','book'],roleNames=['总控','硬件','嵌入式','软件','设计','营销','运维','测试','记忆治理'];
let data,view='home',project='',keyword='',filter='',busy=false,loading=false,modalAction=null,notify;
const date=x=>x?new Date(x).toLocaleString('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}):'尚无记录';
const clock=x=>x?new Date(x).toLocaleTimeString('zh-CN',{hour12:false}):'—';
const badge=(icon,i=0,n=19)=>`<span class="badge" style="--tone:${colors[i][0]};--pale:${colors[i][1]}">${ic(icon,n)}</span>`;
const tag=(s,c='')=>`<span class="tag ${c||(['done','recorded','已验证','submitted'].includes(s)?'good':['blocked','human','待复核'].includes(s)?'bad':['review','open','consult','待验证','help'].includes(s)?'warn':['ready','running','queued'].includes(s)?'info':'')}">${h(states[s]||s)}</span>`;
const act=(cmd,text,cls='btn',icon='')=>`<button type="button" class="${cls}" data-act="${h(cmd)}">${icon?ic(icon,16):''}${text}</button>`;
const iconBtn=(cmd,icon,label,cls='')=>`<button type="button" class="ico ${cls}" aria-label="${label}" title="${label}" data-act="${cmd}">${ic(icon,17)}</button>`;
const link=(cmd,text)=>act(cmd,text+ic('next',13),'link');
const head=(text,side='')=>`<div class="panelhead row"><h2>${text}</h2>${side}</div>`;
const empty=(text,desc='',action='')=>`<div class="empty">${ic('box',30)}<h3>${text}</h3><p>${desc}</p>${action}</div>`;
const panel=(title,body,side='')=>`<section class="box space">${head(title,side)}${body}</section>`;
const opt=(v,t,sel=false)=>`<option value="${h(v)}" ${sel?'selected':''}>${h(t)}</option>`;
const fit=x=>!project||x.project===project, mine=()=>data.tasks.filter(fit), drafts=()=>data.gov.drafts.filter(fit),issues=()=>data.jobs.filter(j=>fit(j)&&['human','consult'].includes(j.state));
const label=(a,b)=>`<div class="detail"><small>${h(a)}</small><p>${h(b||'—')}</p></div>`;
function toast(t){clearTimeout(notify);$('toast').textContent=t;notify=setTimeout(()=>$('toast').textContent='',3500)}
async function api(op,params={}){
 const r=await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json','X-Console':'1'},body:JSON.stringify({op,...params})});
 if(r.status===401){locked();throw Error('请从本机启动器打开')}
 const j=await r.json();if(!r.ok)throw Error(j.error||'访问失败');return j
}
function locked(){data=null;modal.close();root.innerHTML=`<section class="lock"><img src="/mark.svg" width="44" alt=""><h2>从这台 Mac 打开控制台</h2><p>运行「打开 Agent 控制台.command」完成本机验证。也可以在终端运行下方命令。</p><code>@BASE@/app/bin/agent-console open</code></section>`}
async function refresh(){if(loading)return;loading=true;try{data=await api('data');if(!modal.open)render()}catch(e){toast(e.message);if(!data)locked()}finally{loading=false}}
function nav(k,n=0){return `<button class="nav ${view===k?'sel':''}" data-act="nav:${k}">${ic(k)}${names[k]}${n?'<i>'+n+'</i>':''}</button>`}
function render(){
 const g=data.gov,unread=data.messages.filter(x=>fit(x)&&!x.ack_at).length,pending=drafts().filter(x=>x.state==='open').length;
 const projects=[...new Set([...data.tasks,...data.messages,...g.drafts].map(x=>x.project))].sort();
 const health=g.last_scan&&!g.scan_error&&Date.now()-Date.parse(g.last_scan)<180000;
 const sub={home:'查看团队分工、任务进度与后台运行状态',task:'按项目跟进依赖、执行与验收',team:Object.values(data.profiles).filter(x=>x.enabled).length+' 个启用角色 · 点击查看任务、配置和历史版本',mail:'项目内部通信 · 查看消息不会自动确认收件',run:'仅处理明确授权的任务 · 同时运行一个进程',retro:'根据实际任务事件生成本机草稿，审核后才进入共享库',book:'全局共享经验 · 只有已验证的卡片参与跨项目检索'};
 root.innerHTML=`<aside id="sidebar"><div class="logo"><img src="/mark.svg" alt="">Agent 控制台</div><div class="group">协作空间</div>${nav('home')}${nav('task')}${nav('team')}${nav('mail',unread)}<div class="gap"></div><div class="group">运行与知识</div>${nav('run',issues().length)}${nav('retro',pending)}${nav('book',(g.alerts||[]).length)}<div class="spacer"></div><button class="nav" data-act="help">${ic('help')}使用说明</button><div class="identity line"><div class="avatar">B</div><div><b>Local</b><small>本机工作区</small></div></div></aside>
 <main><header class="top"><div class="line">${iconBtn('menu','menu','菜单','mobile')}<span class="hide sub">工作区</span><span class="hide">${ic('next',13)}</span><b>${names[view]}</b></div><div class="line"><div class="line">${ic('folder',16)}<select id="project" aria-label="选择项目" ${view==='book'?'disabled':''}>${opt('',view==='book'?'全局经验库':'全部项目')}${view==='book'?'':projects.map(p=>opt(p,p,p===project)).join('')}</select></div><span class="divider"></span><span class="live" style="color:${health?'':'#a96312'}"><i class="dot"></i>${health?'巡检正常':'巡检待查'}</span>${iconBtn('refresh','refresh','刷新数据')}</div></header>
 <div class="wrap"><div class="head"><div><h1>${names[view]}</h1><p>${sub[view]}</p></div><div class="line">${['book','retro'].includes(view)?act('scan','立即巡检','btn','refresh'):view==='run'?pauseButton():view==='team'?act('profile','新建角色','btn primary','plus'):act('add','新建任务','btn primary','plus')}</div></div><div id="content"></div></div></main>`;
 $('content').innerHTML=view==='home'?overview():view==='team'?teamView():section();
}
function pauseButton(){return data.settings.paused?act('resume','恢复调度','btn','play'):act('pause','暂停调度','btn','pause')}
function overview(){
 const t=mine(),g=data.gov,open=drafts().filter(x=>x.state==='open'),waiting=t.filter(x=>x.state==='review'),doing=t.filter(x=>x.state==='running'),fault=t.filter(x=>x.state==='blocked');
 const metrics=[['task','项目任务',t.length,'task',''],['run','执行中',doing.length,'task:running',''],['clock','待验收',waiting.length,'task:review',''],['retro','待整理复盘',open.length,'retro:open','']];
 const stats=`<section class="stats">${metrics.map(([icon,k,v,navto],i)=>`<button class="metric" data-act="nav:${navto}">${badge(icon,i,21)}<div><span>${k}</span><strong>${v}</strong></div></button>`).join('')}</section>`;
 const coords=[[50,50],[17,17],[17,50],[17,83],[50,17],[83,17],[83,50],[83,83],[50,83]];
 const map=`<div class="map"><svg class="wire" viewBox="0 0 100 100" preserveAspectRatio="none"><path d="M17 17H31Q34 17 34 22V78Q34 83 31 83H17M17 50H83M50 17V83M83 17H69Q66 17 66 22V78Q66 83 69 83H83"/></svg><div class="ring"></div>${coords.map(([x,y],i)=>{
 const k='A0'+i,n=t.filter(r=>r.assignee===k&&r.state==='running').length;
 return `<button style="--x:${x}%;--y:${y}%" data-act="role:${k}" class="node ${i===0?'hub':''}" title="${h(data.roles[k])} · ${n} 项执行中">${badge(roleIC[i],[0,5,1,0,4,2,5,1,3][i],17)}<div><b>${h(data.roles[k].slice(0,5))}</b><small>${k}</small></div><i class="dot ${n?'busy':''}"></i></button>`}).join('')}</div>`;
 const last=data.settings.last_poll,paused=data.settings.paused,ok=last&&(Date.now()-Date.parse(last)<190000||data.runs.some(r=>!r.ended));
 const sys=(ico,k,desc,status,cls)=>`<div class="systemrow"><div class="row"><div class="line">${ic(ico)}${k}</div>${tag(status,cls)}</div><p>${desc}</p></div>`;
 const health=`<section class="box health">${head('系统状态',link('nav:run','调度详情'))}
 ${sys('run','任务调度',`最近检查 · ${clock(last)}`,paused?'已暂停':ok?'运行中':'待检查',paused||!ok?'warn':'good')}
 ${sys('retro','自动复盘',`最近巡检 · ${clock(g.last_scan)}`,g.scan_error||!g.last_scan?'待检查':'已启用',g.scan_error||!g.last_scan?'warn':'good')}
 ${sys('book','经验库',g.memory_error?'来源校验失败':`已验证 ${(g.cards||[]).filter(c=>c.state==='已验证').length} 条 · 待核对 ${(g.alerts||[]).length} 项`,g.memory_error?'待检查':'已连接',g.memory_error?'warn':'good')}
 <div class="quota"><div class="row"><b>调度用量</b><span class="num">${data.runs.length} / 12 次</span></div><div class="bars">${Array.from({length:12},(_,i)=>`<i class="${i<data.runs.length?'used':''}"></i>`).join('')}</div><small>全部项目 · 过去 24 小时</small></div>${pauseButton()}</section>`;
 return stats+`<div class="mid"><section class="box">${head('内置角色分工',link('nav:team','全部 '+Object.keys(data.roles).length+' 个角色'))}${map}</section>${health}</div>`+
 (fault.length||issues().length?`<div class="note warn row space">阻塞任务 ${fault.length} 项 · 等待决策或答复 ${issues().length} 项 ${link(issues().length?'nav:run':'nav:task:blocked','查看')}</div>`:'')+panel('最近任务',taskList(t.slice(0,5)),link('nav:task','全部任务'))
}
function teamView(){const leases=data.leases.filter(fit);
return (leases.length?panel('文件预约',list(leases.map(x=>item('detail:'+data.tasks.findIndex(y=>y.project===x.project&&y.id===x.task),'clock',x.label,x.project+' / '+x.task+' · '+x.owner,tag(x.role),date(x.expires*1000))),'暂无预约')):'')+ `<div class="cards">${Object.entries(data.roles).map(([k,v],i)=>{
 const tasks=mine().filter(x=>x.assignee===k);
 return `<button class="box role" data-act="role:${k}"><div class="row">${badge(roleIC[i]||"hub",i%6)}<code>${k}</code>${tag(!data.profiles[k].enabled?'已停用':data.profiles[k].mode==='manual'?'手动':'只读调度',data.profiles[k].enabled?'info':'warn')}</div><h2>${h(v)}</h2><div class="row"><p>执行中 ${tasks.filter(x=>x.state==='running').length} · 已完成 ${tasks.filter(x=>x.state==='done').length}</p>${ic('next',15)}</div></button>`
}).join('')}</div>`}

const list=(arr,none='暂无记录',desc='')=>arr.length?`<div class="list">${arr.join('')}</div>`:empty(none,desc);
const item=(cmd,icon,title,desc,state='',side='',color=0)=>`<button class="item" data-act="${h(cmd)}">${badge(icon,color,17)}<div class="grow"><strong>${h(title)}</strong><span class="sub">${h(desc)}</span></div><small class="hide">${h(side)}</small>${state}${ic('next',15)}</button>`;
function taskList(ts){return list(ts.map(t=>item('detail:'+data.tasks.indexOf(t),'task',t.title,`${t.project} / ${t.id} · ${t.assignee} ${data.roles[t.assignee]}${t.deps.length?' · 前置 '+t.deps.join('、'):''}`,tag(t.state),date(t.updated),t.state==='done'?1:0)),'暂无任务','新建任务并指定负责人后，这里会显示最新进度。')}
const contains=(...a)=>a.join(' ').toLowerCase().includes(keyword.trim().toLowerCase());
function section(){
 const filters={task:['ready','running','blocked','waiting','review','done'],mail:['未确认','已确认'],run:['queued','running','help','human','consult','submitted','stale','deciding','released','advised','cancelled'],retro:['open','dismissed','recorded'],book:['待验证','已验证','待复核','已失效']};
 return `<div class="toolbar"><input id="search" type="search" placeholder="搜索名称、编号或角色" value="${h(keyword)}" aria-label="搜索"><select aria-label="筛选状态" id="filter">${opt('','所有状态')}${filters[view].map(x=>opt(x,states[x]||x,x===filter)).join('')}</select></div><div id="results">${results()}</div>`
}
function results(){
 const g=data.gov,f=s=>!filter||filter===s;
 if(view==='task'){
 const all=mine().filter(t=>f(t.state)&&contains(t.title,t.id,t.assignee,t.project,data.roles[t.assignee]));
 return panel('任务列表',taskList(all),tag(all.length+' 项'))}
 if(view==='mail')return panel('内部消息',list(data.messages.filter(m=>fit(m)&&f(m.ack_at?'已确认':'未确认')&&contains(m.project,m.sender,m.receiver,m.task)).map(m=>item('message:'+m.id,'mail',`${m.sender}  →  ${m.receiver}  ·  ${m.project}  ${m.task||''}`,`#${m.id} · ${events[m.kind]||m.kind}`,tag(m.ack_at?'已确认':'未确认',m.ack_at?'':'info'),date(m.created))),'收件箱为空','任务通知和项目内通信会汇总到这里。'));
 if(view==='run')return `<div class="note space">调度${data.settings.paused?'已暂停':'已启用'} · 最近检查 ${date(data.settings.last_poll)} · 全局 24 小时内调用 ${data.runs.length} / 12 次。普通建单不启动模型。</div>`+panel('调度授权单',list(data.jobs.filter(j=>fit(j)&&f(j.state)&&contains(j.task,j.role,j.project,j.id)).map(j=>item('job:'+j.id,'run',`#${j.id} · ${j.project} / ${j.task}`,`${j.mode==='advice'?'A00 咨询':j.role+' 执行 '+j.attempts+'/'+j.budget+' 次'} · A00 判断 ${j.escalations} 次`,tag(j.state),date(j.updated))),'暂无匹配的授权单','在 Codex 中明确授权指定任务后，后台才会执行。'))+
 panel('最近 24 小时调用',list(data.runs.filter(fit).map(r=>`<div class="item">${h(r.project)} / ${h(r.task)} · ${h(r.role)}<span class="grow"></span>${tag(r.outcome||'running')}<small>${date(r.started*1000)}</small></div>`),'暂无调用'));
 if(view==='retro'){
 const reports=[1,7,30].map(n=>g.reports.find(r=>r.data.days===n)).filter(Boolean);
 return `<div class="cards space">${reports.map(({data:d})=>`<div class="box role" style="min-height:120px"><div class="row"><b>过去 ${d.days} 天</b><small>全部项目</small></div><p>验收通过 ${d.approved} · 退回 ${d.rejected} · 阻塞 ${d.blocked}</p><small>运行异常 ${d.errors} 次</small></div>`).join('')}</div>`+
 ((g.repeated||[]).some(fit)?panel('30 天内反复出现的事件',list(g.repeated.filter(fit).map(r=>item('role:'+r.role,'alert',r.project+' · '+r.role+' · '+({block:'阻塞',reject:'退回',error:'调用失败',expired:'进程中断'}[r.action]),'涉及 '+r.tasks+' 个任务，点击核对当前分工',tag(r.total+' 次','warn'),'',2)))):'')+
 panel('本地复盘草稿',list(drafts().filter(d=>f(d.state)&&contains(d.project,d.task,d.category,d.data.goal)).map(d=>item('draft:'+g.drafts.indexOf(d),'retro',d.category+' · '+d.project+' / '+d.task,d.summary,tag(d.state),date(d.updated),3)),'暂无匹配的复盘','验收、退回、阻塞或执行异常后，下次巡检会生成草稿。'))+
 `<div class="note">每分钟巡检一次，草稿保留在本机。只有已验收且登记过记忆项目的任务，才能由你确认后提炼为待验证卡。</div>`}
 if(view==='book'){
 if(g.memory_error)return `<div class="note warn">来源校验失败，已停用卡片操作。请先核对 agent-memory check，再重新巡检。</div>`;
 return panel('待核对事项',list((g.alerts||[]).map(a=>item('card:'+a.id,'alert',a.title,a.why,tag(a.kind,'warn'),'',2)),'没有待核对事项','自动比对相似标题、问题与方法，提示长期未复验的卡片。'))+
 panel('共享经验',list((g.cards||[]).filter(c=>f(c.state)&&contains(c.domain,c.id,c.title,c.tags)).map(c=>item('card:'+c.id,'book',c.title,c.domain+' · 复用成功 '+c.successes+' 次 / 失败 '+c.failures+' 次',tag(c.state),c.last,1)),'暂无匹配的经验','授权交接或手动确认复盘后，经验会出现在这里。'),`<small>核对时间 · ${clock(g.checked*1000)}</small>`)}
}
function openPanel(title,body){
 modalAction=null;modal.innerHTML=`<div class="modalTitle row"><h2>${h(title)}</h2>${iconBtn('close','close','关闭')}</div><div class="inside">${body}<div class="err" id="err" role="alert"></div></div>`;
 if(!modal.open)modal.showModal();modal.scrollTop=0;
}
const field=(k,n,v='',max=240,required=true)=>`<label>${h(n)}<input name="${h(k)}" maxlength="${max}" value="${h(v)}" ${required?'required':''}></label>`;
const select=(key,text,values,chosen)=>`<label>${text}<select name="${key}">${Object.entries(values).map(([k,v])=>opt(k,v,k===chosen)).join('')}</select></label>`;
const agree=t=>`<label class="line"><input type="checkbox" required name="consent">${h(t)}</label>`;
function form(title,intro,fields,button,handler){
 openPanel(title,intro+`<form id="actionForm" class="form">${fields}<button type="submit" class="btn primary">${button}</button></form>`);
 modalAction=handler
}
const hint=t=>`<div class="note">${h(t)}</div>`;
function create(){
 const choices=tool=>Object.fromEntries(Object.entries(data.roles).filter(([k])=>data.profiles[k].enabled&&data.profiles[k].tools.includes(tool)).map(([k,v])=>[k,k+' · '+v]));
 form('新建任务',hint('以 A00 建单。仅登记到本机任务池，不启动模型。'),
 `<div class="cols">${field('project','项目代号',project,64)}${field('id','任务编号','',64)}</div>${field('title','任务名称','',160)}
 <div class="cols">${select('role','执行角色',choices('work'),'A03')}${select('reviewer','验收角色',choices('review'),'A00')}</div>
 ${field('scope','允许修改的范围','',800)}${field('acceptance','验收标准','',800)}
 <div class="cols">${select('priority','优先级',{1:'低',2:'中',3:'高'},'2')}${field('deps','前置编号，用逗号分隔','',400,false)}</div>`,'创建任务',async a=>{
 await api('add',{...a,priority:+a.priority,deps:a.deps.split(/[，,\s]+/).filter(Boolean)});
 project=a.project;view='task';keyword=filter='';return '已建单，未启动模型'
 })
}
const fieldNames={title:'标题',domain:'领域',tags:'关键词',problem:'问题',cause:'原因',method:'可复用做法',applies:'适用条件',excludes:'不适用条件',verify:'验证方法'};
function draft(i){
 const d=data.gov.drafts[i],x=d.data,can=data.gov.registered?.includes(d.project)&&!data.gov.memory_error&&data.tasks.some(t=>t.project===d.project&&t.id===d.task&&t.state==='done');
 const details=label(d.project+' / '+d.task,d.summary)+label('本次目标',x.goal)+label('退回或阻塞记录',x.reason)+label('恢复记录',x.recovery)+label('提交证据',x.evidence)+label('验收意见',x.verdict)+hint(x.advice);
 openPanel(d.category,details+(d.state==='recorded'?label('已关联',d.card):d.state==='dismissed'?act('reopen:'+i,'重新整理'):`<div class="flow">${can?act('compose:'+i,'提炼经验','btn primary'):''}${act('dismiss:'+i,'仅保留本地记录')}</div>${can?'':hint('须先验收任务并登记同名项目记忆，才能保存共享经验。')}`))
}
function compose(i){
 const d=data.gov.drafts[i],x=d.data;
 const vals={title:x.goal,domain:x.domain,problem:x.reason,method:x.recovery,verify:x.verify};
 form('提炼为待验证卡',hint('核实原因，改写为可迁移做法。去掉客户、路径、账号、私有参数和原始日志。所有字段会进入共享库。'),
 Object.entries(fieldNames).map(([k,v],n)=>field(k,v,(vals[k]||'').slice(0,n<3?80:240),n<3?80:240)).join('')+field('proof','脱敏验证依据，至少 8 字')+agree('我已逐项核对并授权保存到共享库'),'确认保存为待验证',async a=>{
 const {proof,consent,...card}=a;
 const j=await api('record',{project:d.project,id:d.task,rev:d.rev,card,proof,confirmed:consent==='on'});
 return '已关联经验 '+j.card
 })
}
function showCard(key,audit=false){
 const c=data.gov.cards.find(i=>i.id===key),info=label(c.id,c.state)+Object.entries(fieldNames).map(([k,v])=>label(v,c[k])).join('');
 if(!audit)return openPanel('经验详情',info+act('audit:'+key,'更新复验结论'));
 form('复验经验',info,select('outcome','处置方式',{suspend:'暂停，转待复核',verify:'验证通过，允许共享检索',retire:'退役，保留历史'},'suspend')+field('proof','独立复验过程与证据，至少 8 字')+agree('我确认以上判断并授权更新卡片状态'),'保存复验结论',async a=>{
 await api('audit',{...a,id:key,sha256:c.sha256,confirmed:a.consent==='on'});return '已更新复验结论'
 })
}


const capabilities={work:'执行任务',review:'独立验收',mail:'内部消息',reserve:'文件预约',memory:'读取项目记忆',evidence:'引用已验收成果'};
function roleEditor(id){
 let i=9;while(data.roles['A'+String(i).padStart(2,'0')])i++
 const key=id||'A'+String(i).padStart(2,'0')
 const x=data.profiles[key]||{name:'',instructions:'',skills:[],projects:project?[project]:[],enabled:true,mode:'manual',budget:1,tools:['work','mail'],rev:0};
 const split=t=>t.split(/[，,、\s]+/).filter(Boolean);
 form(id?'编辑角色 · '+id:'新建角色',hint('角色只在获准的项目中生效。选择只读调度后，仍须逐单授权。技能标签仅描述专长，不安装程序。'),
 `<div class="cols">${id?label('角色编号',id):field('key','角色编号',key,7)}${field('name','角色名称',x.name,36)}</div>
 <label>职责说明<textarea required name="instructions" maxlength="600" placeholder="例如，逐项核对参数、来源和生效日期">${h(x.instructions)}</textarea></label>
 ${field('projects','项目代号 · 逗号分隔，* 表示全部普通项目',x.projects.join(','),1000)}
 ${field('skills','技能标签 · 逗号分隔',x.skills.join(','),500,false)}
 <fieldset class="rights"><legend>允许的操作</legend>${Object.entries(capabilities).map(([k,v])=>`<label class="line"><input type="checkbox" name="perm_${k}" ${x.tools.includes(k)?'checked':''}>${v}</label>`).join('')}</fieldset>
 <div class="cols">${select('mode','执行方式',{manual:'手动',readonly:'允许授权只读调度'},x.mode)}${select('budget','每单执行尝试上限',{1:'1 次',2:'2 次',3:'3 次'},String(x.budget))}</div>
 ${select('enabled','角色状态',{yes:'启用',no:'停用并保留历史'},x.enabled?'yes':'no')}
 ${agree('已核对项目与能力范围，保存新的配置版本')}`,id?'保存新版本':'创建角色',async a=>{
 const config={name:a.name,instructions:a.instructions.replace(/\s+/g,' ').trim(),projects:split(a.projects),skills:split(a.skills),mode:a.mode,budget:+a.budget,enabled:a.enabled==='yes',tools:Object.keys(capabilities).filter(k=>a['perm_'+k])};
 await api('role-set',{confirmed:true,key:id||a.key,config,rev:x.rev});return '已保存角色版本，未启动模型'
 })
}

async function click(key){
 const [cmd,id,extra]=key.split(':');
 if(cmd==='nav'){modal.close();view=id;keyword='';filter=extra||'';render();window.scrollTo(0,0)}
 if(cmd==='menu')$('sidebar').classList.toggle('expanded')
 if(cmd==='close')modal.close()
 if(cmd==='refresh'){await refresh();toast('已请求最新数据')}
 if(cmd==='scan'){toast('正在核对任务和记忆库…');await api('scan');await refresh();toast(data.gov.memory_error?'请检查记忆库状态':'已完成巡检')}
 if(cmd==='add')create();
 if(cmd==='help')openPanel('使用说明',label('01  建单','指定任务范围、执行和验收角色。可在 Codex 里说“以 A03 领取指定任务”。建单不会消耗模型用量。')+label('02  自动调度','在 Codex 会话明确授权任务编号、材料和可用次数。控制台可暂停新调度，查看异常和撤回授权。')+label('03  验收','请指定的验收角色在 Codex 核对实际产物，验收后才解锁下游。内部消息不会唤醒原聊天窗口。')+label('04  复盘与共享','后台只根据任务事件生成本地草稿，不读聊天、不调用模型。手动核对脱敏后入库，复验通过后才可跨项目检索。')+hint('服务仅在本机运行，数据每 15 秒刷新。若登录过期，请重新运行本机启动器。'))
 if(cmd==='profile')roleEditor(id);
 if(cmd==='versions'){
   const history=await api('role-history',{key:id});
   openPanel(id+' · 配置历史',history.versions.map(x=>label('v'+x.rev+' · '+date(x.changed)+' · '+x.actor,x.config.name+' · '+(x.config.enabled?'启用':'停用')+' · '+x.config.projects.join('、')+' · '+x.config.tools.join('、')+' · '+x.config.mode+' / '+x.config.budget+' · '+x.config.skills.join('、')+' · '+x.config.instructions)).join(''))
 }
 if(cmd==='role'){
 const cfg=data.profiles[id];
 const t=mine().filter(x=>x.assignee===id||x.reviewer===id&&x.state==='review');
 openPanel(id+' · '+data.roles[id],'<div class="line">'+act('profile:'+id,'编辑角色','btn primary')+act('versions:'+id,'版本历史')+'</div>'+label('职责 · v'+cfg.rev,cfg.instructions)+label('项目权限',cfg.projects.join('、'))+label('技能标签',cfg.skills.join('、'))+label('工具',cfg.tools.map(k=>capabilities[k]).join('、'))+label('当前分工',`负责或待验收 ${t.length} 项 · 未确认消息 ${data.messages.filter(m=>fit(m)&&m.receiver===id&&!m.ack_at).length} 条`)+taskList(t)+hint('这是逻辑角色。仅在已授权的工作运行时占用模型。'))}
 if(cmd==='detail'){
 const t=data.tasks[id],j=await api('detail',{project:t.project,id:t.id}),x=j.task;
 openPanel(x.project+' / '+x.id,`<div class="row"><h2>${h(x.title)}</h2>${tag(x.state)}</div>`+label('执行与验收',x.assignee+' → '+x.reviewer+' · 版本 '+x.rev)+label('范围',x.scope)+label('验收标准',x.acceptance)+label('前置任务',j.prerequisites.map(z=>z.id+' '+states[z.state]).join('、')||'无')+(j.leases||[]).map(v=>label('已预约 · '+v.label,v.role+' · '+v.owner+' · 到期 '+date(v.expires*1000))).join('')+label('进展',x.note)+label('提交产物',x.artifact)+label('证据',x.evidence)+'<h3>最近事件</h3>'+j.history.map(e=>label(date(e.created)+' · '+e.role,(events[e.action]||e.action)+' '+(e.detail.note||''))).join(''))}
 if(cmd==='message'){
 const m=data.messages.find(m=>m.id===+id),j=await api('message',{project:m.project,id:+id});
 openPanel(m.sender+' → '+m.receiver,label('所属项目',m.project)+label('消息',j.body)+label('回执',j.receipt||'暂未确认'))}
 if(cmd==='job'){
 const j=data.jobs.find(x=>x.id===+id),title=j.project+' / '+j.task;
 openPanel('授权单 #'+id,label(title,states[j.state]||j.state)+label('执行额度',j.attempts+' / '+j.budget+' 次 · A00 '+j.escalations+' / 1 次')+label('最近结果',j.note)+(['human','consult','queued','help','running','deciding'].includes(j.state)?`<div class="flow">${act('cancel:'+id,'撤回授权') }${['human','consult'].includes(j.state)?act('resolve:'+id,'记录决定','btn primary'):''}</div>`:''))}
 if(cmd==='pause'||cmd==='resume'){
 const pause=cmd==='pause',pending=data.jobs.filter(j=>['queued','help'].includes(j.state));
 form(pause?'暂停自动调度':'恢复自动调度',hint(pause?'暂停全部项目后续调用，正在运行的任务会继续。':'恢复全部项目的有效授权，后续执行可能消耗 Codex 用量。')+label('排队中的授权单',pending.map(j=>j.project+' / '+j.task+' #'+j.id).join('、')||'无'),agree('确认以上全局操作'),pause?'确认暂停':'确认恢复',async a=>{await api(cmd,{confirmed:a.consent==='on'});return '调度状态已更新'})}
 if(cmd==='cancel'||cmd==='resolve'){
 const j=data.jobs.find(x=>x.id===+id);
 form((cmd==='cancel'?'撤回授权 #':'记录决定 #')+id,hint(j.project+' / '+j.task+' · '+(cmd==='cancel'?'撤回后不再接收此单的在途结果。':'只记录决定并交还人工，不会追加模型调用。')),field('note','原因或决定','',440)+agree('确认操作此授权单'),'确认',async a=>{await api(cmd,{...a,project:j.project,id:+id,confirmed:a.consent==='on'});return '授权单已更新'})}
 if(cmd==='draft')draft(+id)
 if(cmd==='compose')compose(+id)
 if(cmd==='card'||cmd==='audit')showCard(id,cmd==='audit')
 if(cmd==='dismiss'||cmd==='reopen'){
 const d=data.gov.drafts[id];await api(cmd,{project:d.project,id:d.task,rev:d.rev});modal.close();await refresh();toast('本地复盘状态已更新')}
}
document.addEventListener('click',e=>{
 if(busy)return;
 const b=e.target.closest('[data-act]');
 if(!b){if(!e.target.closest('aside'))$('sidebar')?.classList.remove('expanded');return}
 click(b.dataset.act).catch(x=>{if(modal.open)$('err').textContent=x.message;else toast(x.message)})
})
document.addEventListener('input',e=>{if(e.target.id==='search'){keyword=e.target.value;$('results').innerHTML=results()}})
document.addEventListener('change',e=>{
 if(e.target.id==='project'){project=e.target.value;render()}
 if(e.target.id==='filter'){filter=e.target.value;$('results').innerHTML=results()}
})
modal.addEventListener('submit',async e=>{
 e.preventDefault();if(busy||!modalAction)return;
 busy=true;const btn=e.target.querySelector('[type=submit]');btn.disabled=true;
 try{const message=await modalAction(Object.fromEntries(new FormData(e.target)));modal.close();await refresh();toast(message)}
 catch(x){$('err').textContent=x.message}
 finally{busy=false;btn.disabled=false}
})
modal.addEventListener('cancel',e=>{if(busy)e.preventDefault()})
window.addEventListener('hashchange',()=>{if(location.hash)location.reload()})
;(async()=>{
 const ticket=location.hash.slice(1);history.replaceState(null,'','/');
 if(ticket){try{await api('login',{ticket})}catch(e){toast(e.message)}}
 await refresh()
 setInterval(()=>{if(data&&!document.hidden&&!modal.open&&!busy&&!$('sidebar')?.classList.contains('expanded')&&!['INPUT','SELECT'].includes(document.activeElement.tagName))refresh()},15000)
})()
