import SwiftUI
import AppKit
import WebKit
import UniformTypeIdentifiers

typealias Obj = [String:Any]
let resources=Bundle.main.resourceURL!
let appVersion = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "—"
let accent=Color(red:0.02,green:0.44,blue:0.39)
let ink=Color(red:0.09,green:0.19,blue:0.22)
let quiet=Color(red:0.32,green:0.39,blue:0.43)
let paper=Color(red:0.95,green:0.96,blue:0.96)
let fs=FileManager.default
enum Page:String,CaseIterable {
    case home="资料库",memory="项目记忆",team="协作控制台",move="备份与迁移",access="客户端接入",doctor="环境检查",guide="使用手册"
    var icon:String { switch self {case .home:return "square.grid.2x2";case .memory:return "doc.text.magnifyingglass";case .team:return "person.2";case .move:return "externaldrive";case .access:return "link";case .doctor:return "stethoscope";case .guide:return "book" } }
}
func baseProcess() -> (Process,Pipe,Pipe) {
    let p=Process(),input=Pipe(),output=Pipe()
    p.executableURL=resources.appendingPathComponent("runtime/bin/python3.11")
    p.arguments=["-I","-B",resources.appendingPathComponent("bridge.py").path]
    p.environment=["PATH":"/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin","HOME":fs.homeDirectoryForCurrentUser.path,"LANG":"en_US.UTF-8","TMPDIR":NSTemporaryDirectory()]
    #if QA
    if let test=ProcessInfo.processInfo.environment["AGENTSUITE_TEST_HOME"] {p.environment?["HOME"]=test}
    #endif
    let home=p.environment?["HOME"] ?? ""
    p.environment?["PATH"]="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:"+home+"/.local/bin:"+home+"/.cargo/bin"
    #if !QA
    if let env=ProcessInfo.processInfo.environment["CODEX_HOME"] {p.environment?["CODEX_HOME"]=env}
    #endif
    p.standardInput=input;p.standardOutput=output;p.standardError=FileHandle.nullDevice
    return (p,input,output)
}
func request(_ args:Obj) -> Obj {
    let (p,i,o)=baseProcess()
    do {
        let data=try JSONSerialization.data(withJSONObject:args)
        try p.run()
        try i.fileHandleForWriting.write(contentsOf:data)
        try i.fileHandleForWriting.close()
        let res=o.fileHandleForReading.readDataToEndOfFile()
        p.waitUntilExit()
        if let j=try JSONSerialization.jsonObject(with:res) as? Obj {return j}
    } catch { if p.isRunning {p.terminate()} }
    return ["error":"无法启动内置服务。请确认应用已放在本机的应用程序目录，再检查文件权限。"]
}
class Workspace:ObservableObject {
    @Published var state:Obj=[:]
    @Published var page:Page = .home
    @Published var busy=false
    @Published var info=""
    @Published var error=""
    @Published var url:URL?
    @Published var sources:[Obj]=[]
    @Published var project=""
    @Published var newName="我的资料库"
    var console:Process?,pipe:Pipe?
    var key:String{state["selected"] as? String ?? ""}
    var available:Bool{!key.isEmpty}
    var libs:[Obj]{state["libs"] as? [Obj] ?? []}
    var name:String{libs.first{($0["key"] as? String)==key}?["name"] as? String ?? "尚未选择资料库"}
    var path:String{state["folder"] as? String ?? ""}
    var tools:String{state["tools"] as? String ?? ""}
    var managed:Bool{key.count==32}
    var projects:[String]{(state["projects"] as? [String] ?? []).filter{!["shared-experience","personal"].contains($0) && !$0.hasSuffix("-personal")}}
    var note:[String:Int]{state["notice"] as? [String:Int] ?? [:]}
    func dismiss(){info="";error=""}
    func send(_ op:String,_ extra:Obj=[:]){
        guard !busy else{return}
        busy=true;dismiss()
        var a=extra;a["op"]=op
        if a["key"]==nil {a["key"]=key}
        let packet=a
        DispatchQueue.global(qos:.userInitiated).async {
            let r=request(packet)
            DispatchQueue.main.async {
                self.busy=false
                if let e=r["error"] as? String {self.error=e;return}
                if op=="brief" {self.sources=Array((r["sources"] as? [Obj] ?? []).dropFirst());return}
                if op=="export" {self.info=r["message"] as? String ?? "已保存";return}
                if self.key != r["selected"] as? String {self.stop();self.project="";self.sources=[]}
                self.state=r
                if let msg=r["message"] as? String { self.info=msg }
                if let warning=r["warning"] as? String {self.error=warning}
                if op=="import" || op=="create" {self.page = .home;self.info=op=="import" ? "已校验并切换至新副本。调度暂停。下一步请打开「客户端接入」核对全局规则。" : "资料库已创建，可开始使用。"}
            }
        }
    }
    func stop(){
        url=nil
        try? pipe?.fileHandleForWriting.close()
        pipe=nil;console=nil
    }
    func start(){
        guard available && url==nil && !busy else{return}
        let (p,i,o)=baseProcess()
        guard var msg=try? JSONSerialization.data(withJSONObject:["op":"serve","key":key]) else{return}
        msg.append(10)
        do {
            try p.run()
            try i.fileHandleForWriting.write(contentsOf:msg)
            console=p;pipe=i;busy=true
            DispatchQueue.global().async {
                let data=o.fileHandleForReading.availableData
                let r=(try? JSONSerialization.jsonObject(with:data)) as? Obj
                DispatchQueue.main.async {
                    self.busy=false
                    guard let s=r?["url"] as? String,let u=URL(string:s),u.host=="127.0.0.1" else {self.stop();self.error="无法建立本机控制台会话，请检查资料库或重新打开。";return}
                    self.url=u
                }
            }
        } catch {stop();busy=false;self.error="本地控制台启动失败。"}
    }
}
struct Console: NSViewRepresentable {
    let url:URL
    class Delegate:NSObject,WKNavigationDelegate,WKUIDelegate{
        let origin:URL
        init(_ u:URL){origin=u}
        func webView(_ webView:WKWebView, decidePolicyFor action:WKNavigationAction,decisionHandler:@escaping(WKNavigationActionPolicy)->Void){
            let u=action.request.url
            decisionHandler(u?.host=="127.0.0.1" && u?.scheme=="http" && u?.port==origin.port ? .allow : .cancel)
        }
        func webView(_ webView:WKWebView,runJavaScriptConfirmPanelWithMessage message:String,initiatedByFrame frame:WKFrameInfo,completionHandler:@escaping(Bool)->Void){
            let a=NSAlert();a.messageText=message;a.addButton(withTitle:"确认");a.addButton(withTitle:"取消")
            completionHandler(a.runModal() == .alertFirstButtonReturn)
        }
        func webView(_ webView:WKWebView,runJavaScriptAlertPanelWithMessage message:String,initiatedByFrame frame:WKFrameInfo,completionHandler:@escaping()->Void){
            let a=NSAlert();a.messageText=message;a.runModal();completionHandler()
        }
    }
    func makeCoordinator()->Delegate{Delegate(url)}
    func makeNSView(context:Context)->WKWebView{
        let c=WKWebViewConfiguration();c.websiteDataStore = .nonPersistent()
        let v=WKWebView(frame:.zero,configuration:c)
        v.navigationDelegate=context.coordinator;v.uiDelegate=context.coordinator
        v.load(URLRequest(url:url));return v
    }
    func updateNSView(_ view:WKWebView,context:Context){}
}
struct Handbook:View{
    let guide=(try? String(contentsOf:resources.appendingPathComponent("Guide.txt"),encoding:.utf8)) ?? "AgentSuite"
    var body:some View{
        ScrollView{Text(guide).lineSpacing(6).textSelection(.enabled).padding(28).frame(maxWidth:.infinity,alignment:.leading)}
    }
}
struct Plate<Content:View>:View {
    @ViewBuilder var content:()->Content
    var body:some View{VStack(alignment:.leading,spacing:13,content:content).padding(21).frame(maxWidth:.infinity,alignment:.leading).background(.white,in:RoundedRectangle(cornerRadius:15)).overlay(RoundedRectangle(cornerRadius:15).stroke(ink.opacity(0.075)))}
}
struct Detail:View{
    let value:String
    init(_ text:String){value=text}
    var body:some View{Text(value).foregroundColor(quiet).lineSpacing(4).fixedSize(horizontal:false,vertical:true).textSelection(.enabled)}
}
struct Head:View{
    let title:String
    init(_ t:String){title=t}
    var body:some View{Text(title).font(.system(size:17,weight:.semibold))}
}
class FormFields: ObservableObject {
    @Published var restore=false
    @Published var password=""
    @Published var retype=""
    @Published var label="迁入的资料库"
}
struct Move:View{
    @ObservedObject var w:Workspace
    @StateObject private var form=FormFields()
    var valid:Bool{form.password.count>=12 && (form.restore ? !form.label.isEmpty : form.password==form.retype && w.available)}
    func submit(){
        guard valid else{return}
        var a:Obj=["password":form.password,"name":form.label]
        if form.restore {
            let p=NSOpenPanel();p.canChooseDirectories=false;p.allowsMultipleSelection=false
            p.message="选择由 AgentSuite 导出的 .agentsuite 迁移文件"
            guard p.runModal() == .OK,let u=p.url else{return}
            a["path"]=u.path
        } else {
            let p=NSSavePanel()
            p.nameFieldStringValue="AgentSuite-"+String(ISO8601DateFormatter().string(from:Date()).prefix(10))+".agentsuite"
            p.canCreateDirectories=true;p.message="请指定新文件名，应用不会覆盖其他迁移包。"
            guard p.runModal() == .OK,let u=p.url else{return}
            a["path"]=u.pathExtension.lowercased()=="agentsuite" ? u.path:u.appendingPathExtension("agentsuite").path
        }
        form.password="";form.retype=""
        w.send(form.restore ? "import":"export",a)
    }
    var body:some View {
        Plate {
            Picker("操作",selection:$form.restore){ Text("加密导出").tag(false);Text("导入新副本").tag(true) }.pickerStyle(.segmented).labelsHidden().frame(width:310).onChange(of:form.restore){_ in form.password="";form.retype="";w.dismiss()}
            Divider()
            if form.restore {
                Head("导入到独立资料库")
                Detail("输入导出时的密码，再选择文件。密码或校验有误时不会切换资料库。导入后保留原库，旧授权取消，执行中的任务转为阻塞。")
                TextField("新资料库名称",text:$form.label)
            } else {
                Head(w.available ? w.name:"先在资料库页面选择来源")
                Detail("整库导出包含所有登记记忆（含个人记忆）、历史、回执、角色、任务、消息、复盘和受管成果副本。请先核对范围并暂停编辑。")
                Detail("不会复制登录目录、模型或外部工程。请自行检查正文和成果中是否有敏感信息。")
            }
            SecureField(form.restore ? "迁移包密码":"设置密码，至少 12 个字符",text:$form.password)
            if !form.restore {SecureField("再次输入密码",text:$form.retype)}
            HStack{
                Button(form.restore ? "选取文件并导入…":"选择位置并导出…",action:submit).buttonStyle(.borderedProminent).disabled(!valid)
                if !form.restore && !form.retype.isEmpty && form.password != form.retype {Text("两次密码不一致").foregroundColor(.red)}
            }
        }.textFieldStyle(.roundedBorder).controlSize(.large).onAppear{if !w.available {form.restore=true}}
        Plate {
            Head("换机核对")
            Detail("① 加密包与密码分开保存。密码遗失无法找回。此版限 512 MiB，最多 30,000 项。")
            Detail("② 导入后检查项目、角色、任务和成果。需要重新指定路径的文档列在 migration.json。旧执行权、文件预约和客户端登录不会继承。")
            Detail("③ 若要使用新资料库，在 Codex 中打开对应工作目录，确认命令入口和项目代号。外部工程另行迁移。")
        }
    }
}
struct Access:View {
    @ObservedObject var w:Workspace
    var key:String{w.state["failed"] as? String ?? w.key}
    var a:Obj{w.state["access"] as? Obj ?? [:]}
    var c:Obj{a["client"] as? Obj ?? [:]}
    var results:[Obj]{w.state["tests"] as? [Obj] ?? []}
    var current:String{w.libs.first{($0["key"] as? String)==key}?["name"] as? String ?? "未选择资料库"}
    func yes(_ k:String)->Bool{a[k] as? Bool == true}
    func str(_ k:String)->String{a[k] as? String ?? ""}
    func requestAction(_ op:String,_ fields:Obj=[:]){
        var p=fields;p["key"]=key;p["revision"]=str("revision")
        w.send(op,p)
    }
    func confirm(_ op:String,_ title:String,_ body:String,_ fields:Obj=[:]){
        let dialog=NSAlert()
        dialog.messageText=title
        dialog.informativeText="目标资料库  "+current+"  "+String(key.prefix(6))+"\n\n"+body
        dialog.addButton(withTitle:"继续");dialog.addButton(withTitle:"取消")
        if dialog.runModal() == .alertFirstButtonReturn {requestAction(op,fields)}
    }
    func pick(_ model:Bool){
        let panel=NSOpenPanel()
        panel.canChooseDirectories=true;panel.canChooseFiles=false;panel.allowsMultipleSelection=false;panel.showsHiddenFiles=true
        panel.message=model ? "选择 Ollama 的 models 文件夹，仅导入校验匹配的模型。":"选择 Codex 正在使用的配置目录（通常为 ~/.codex）。"
        if panel.runModal() == .OK,let u=panel.url{
            if model {copyModel(u.path)}
            else {requestAction("profile",["path":u.path])}
        }
    }
    func copyModel(_ path:String){
        confirm("model","导入本地语义模型？","仅复制匹配的 qwen3-embedding:0.6b，约 610 MiB。已有模型目录会保留为备份。不会联网下载。",["source":path])
    }
    var entry:some View{
        Plate{
            HStack{
                Head(current)
                if yes("managed"){Text(String(key.prefix(6))).font(.caption.monospaced()).foregroundColor(quiet)}
                Spacer()
                Label(str("summary"),systemImage:yes("active") ? "checkmark.circle.fill":"info.circle").foregroundColor(yes("active") ? accent:Color.orange)
            }
            if !str("linked").isEmpty && !yes("active"){Detail("Codex 当前仍指向  "+str("linked"))}
            Detail("生效文件  "+str("path"))
            HStack{
                if yes("canBind"){
                    Button("一键接入 Codex"){
                        confirm("bind","将此库接入 Codex 全局规则？","先隔离验收，再备份并更新以下文件。\n"+str("path")+"\n只替换受管段，保留其他规则。请先关闭对此文件的编辑。新会话读取配置，项目规则仍可能覆盖它。")
                    }.buttonStyle(.borderedProminent).disabled(!w.available || c["found"] as? Bool != true)
                }
                if yes("canRepair"){
                    Button("修复接入段"){confirm("relink","恢复 AgentSuite 管理的规则段？","备份后重写该段，段内的手工修改只保存在备份。\n"+str("path"))}.disabled(!w.available)
                }
                if yes("canRemove"){
                    Button("解除接入"){confirm("unlink","解除当前全局文件的接入？","将解除「"+str("linked")+"」的全局规则并恢复此前配置。保留其他新增内容和所有资料库。后台复盘可单独关闭。\n"+str("path"))}
                }
                Button("运行完整验收"){requestAction("verify")}.buttonStyle(.borderedProminent)
                if fs.fileExists(atPath:str("backup")){
                    Button("查看备份"){NSWorkspace.shared.open(URL(fileURLWithPath:str("backup")))}
                }
            }.controlSize(.large)
            Detail("接入后请新开 Codex 会话，核对记忆库路径与项目代号。切换本软件的资料库不会自动改写全局接入。")
            if !results.isEmpty{
                Divider()
                ForEach(results.indices,id:\.self){i in
                    let row=results[i],ok=row["ok"] as? Bool == true
                    HStack{
                        Image(systemName:ok ? "checkmark.circle.fill":"exclamationmark.triangle.fill").foregroundColor(ok ? accent:.orange)
                        Text(row["name"] as? String ?? "")
                        Detail(row["detail"] as? String ?? "")
                    }
                }
                Detail("当前库只做读取检查。写入、检索、协作和复盘均使用临时库。验收不会登录、调用模型或验证远端额度。")
            }
        }
    }
    var tools:some View{
        Plate{
            Head("客户端和工具")
            let desktop=c["desktop"] as? String ?? ""
            let cli=c["cli"] as? String ?? ""
            Detail("Codex 桌面版  "+(desktop.isEmpty ? "常用目录未发现":desktop)+"     CLI  "+(cli.isEmpty ? "未发现":cli))
            Detail("请先安装并登录 Codex。若设置了 CODEX_HOME，请核对上方文件。此处选目录只改变检测目标。")
            HStack{
                Button("选择 Codex 配置目录…"){pick(false)}
                Button("使用默认检测"){requestAction("profile",["path":""])}
            }
            if yes("managed"){
                Divider()
                Head("独立库修复")
                Detail(yes("stale") || !w.available ? "工具缺失、版本较旧或安装位置发生变化，建议重建后验收。":"移动软件或安装可选组件后，可重新生成工具路径和沙箱配置。")
                Button("重建工具并验收"){confirm("rebuild","从应用重建本库工具？","请先结束当前库的编辑和任务。旧工具目录会留存，失败时回退。不覆盖记忆或恢复调度授权。")}
            }
        }
    }
    var services:some View{
        Plate{
            Head("后台复盘")
            Detail(str("review"))
            if yes("start"){
                Button("启用后台复盘"){confirm("reviewOn","为本库启用后台复盘？","会立即扫描一次，注册当前用户的登录项，每 15 分钟更新本地复盘草稿。不会自动派工、调用模型或写入正式经验。")}
            }
            if yes("stop"){
                Button("关闭后台复盘"){confirm("reviewOff","关闭本库登录项？","停止定时扫描，现有记录保持不变。")}
            }
            Divider()
            Head("本地语义检索")
            Detail((yes("ollama") ? "发现 Ollama":"未发现 Ollama")+"   ·   "+(yes("model") ? "模型清单和大小匹配":"缺少匹配的模型")+"。组件缺失时仍可使用关键词。")
            if yes("managed"){
                HStack{
                    if yes("availableModel"){Button("复用本机模型"){copyModel("")}}
                    Button("选择 models 文件夹…"){pick(true)}
                }
                Detail("只接受摘要匹配的离线模型。若新安装了 Ollama 或命令行客户端，请重建工具以更新路径。")
            }
        }
    }
    var body:some View {
        if key.isEmpty{Plate{Head("请先选择资料库");Detail("在资料库页选择现有库，或先导入迁移文件。")}}
        else{entry;tools;services}
    }
}

struct Root:View{
    @ObservedObject var w:Workspace
    func go(_ page:Page){if w.page == .team && page != .team {w.stop()};w.dismiss();w.page=page;if page == .team {w.start()}}
    var menu:some View{
        VStack(alignment:.leading,spacing:8){
            HStack(spacing:11){
                Image(systemName:"square.3.layers.3d").font(.system(size:24,weight:.medium)).foregroundColor(.mint)
                Text("AgentSuite").font(.system(size:19,weight:.bold))
            }.padding(.vertical,22).padding(.horizontal,10)
            ForEach(Page.allCases,id:\.self){page in
                Button{go(page)} label:{
                    HStack(spacing:12){
                        Image(systemName:page.icon).frame(width:22)
                        Text(page.rawValue).font(.system(size:14,weight:.medium))
                        Spacer()
                    }.padding(11).contentShape(Rectangle()).background(w.page==page ? Color.white.opacity(0.16):.clear,in:RoundedRectangle(cornerRadius:9))
                }.buttonStyle(.plain).disabled(!w.available && [.memory,.team,.doctor].contains(page))
            }
            Spacer()
            VStack(alignment:.leading,spacing:9) {
                Label("本机运行",systemImage:"internaldrive").font(.system(size:12,weight:.medium)).foregroundColor(.mint)
                Text(w.name).font(.system(size:13,weight:.medium)).lineLimit(3)
                Text("Community   /   \(appVersion)").font(.caption.monospacedDigit()).foregroundColor(.white.opacity(0.6))
            }.padding(12)
        }.padding(.horizontal,14).padding(.bottom,15).frame(width:205).foregroundColor(.white).background(ink)
    }
    func stat(_ k:String,_ title:String)->some View {
        VStack(alignment:.leading,spacing:6){
            Text(k=="projects" ? String(w.projects.count):String(w.state[k] as? Int ?? 0)).font(.system(size:29,weight:.medium,design:.rounded)).monospacedDigit()
            Text(title).font(.callout).foregroundColor(quiet)
        }.frame(maxWidth:.infinity,alignment:.leading)
    }
    var home:some View{
        Group{
            Plate{
                HStack{
                    Head(w.available ? w.name:"欢迎使用 AgentSuite")
                    Spacer()
                    if !w.libs.isEmpty {
                        Picker("切换资料库",selection:Binding(get:{w.key},set:{k in w.send("select",["key":k])})){
                            if !w.available {Text("选择资料库").tag("")}
                            ForEach(w.libs.indices,id:\.self){i in
                                let lib=w.libs[i],key=lib["key"] as? String ?? ""
                                let title = lib["name"] as? String ?? ""
                                let detail = key.count==32 ? "  /  "+String(key.prefix(6)) : ""
                                Text(title+detail).tag(key)
                            }
                        }.labelsHidden().frame(maxWidth:240)
                    }
                }
                if w.available {
                    HStack{stat("projects","普通项目");stat("files","登记文档");stat("roles","角色");stat("tasks","共享任务");stat("messages","消息")}.padding(.vertical,12)
                    Divider()
                    Label((w.state["paused"] as? Bool)==true ? "自动调度已暂停":"调度未暂停，仍须逐单授权",systemImage:"checkmark.shield").foregroundColor(accent)
                    Detail(w.path)
                    HStack{
                        Button("查看项目记忆"){go(.memory)}.buttonStyle(.borderedProminent)
                        Button("进入协作控制台"){go(.team)}
                        Button("备份与迁移"){go(.move)}
                    }.controlSize(.large)
                } else {
                    Detail("已有迁移文件可直接导入。首次使用可新建资料库，自动准备本机运行环境。")
                    Button("导入迁移文件…"){go(.move)}.buttonStyle(.borderedProminent)
                }
            }
            if w.available {
                Plate {
                    HStack{Head("在 Codex 中使用");Spacer();Button("客户端接入与验收"){go(.access)}.buttonStyle(.borderedProminent)}
                    let access=w.state["access"] as? Obj ?? [:]
                    Detail("全局规则  "+(access["summary"] as? String ?? "请核对"))
                    if w.managed {
                        Detail("在 Codex 打开此库的 Workspace 目录，使用该目录中的 AGENTS.md。如需跨项目使用，请到客户端接入页核对全局规则。")
                        Button("在访达显示工作目录"){NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath:w.path).deletingLastPathComponent().appendingPathComponent("Workspace")])}
                    }
                    Detail("命令目录  "+w.tools)
                    if w.managed {
                        Detail("使用此库时请改用上面的命令目录，路径含空格，请加双引号。")
                    }
                    Detail("可在客户端接入页管理后台复盘。跨机授权不会自动继承。")
                }
            }
            if !w.note.isEmpty {
                Plate{
                    Head("迁移核对")
                    Detail("原登记文档 \(w.note["source"] ?? 0) 份，新补初始文档 \(w.note["added"] ?? 0) 份。已重定位成果 \(w.note["mapped"] ?? 0) 份。")
                    Detail("已取消授权 \(w.note["cancelled"] ?? 0) 份，释放预约 \(w.note["released"] ?? 0) 项，待重新分配 \(w.note["review"] ?? 0) 项。检测到 \(w.note["paths"] ?? 0) 份文档含原机绝对路径，需复核。")
                    Button("查看迁移核对清单"){NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath:w.path).deletingLastPathComponent().appendingPathComponent("migration.json")])}
                }
            }
            Plate{
                Head("新建独立资料库")
                Detail("自动安装核心组件，创建空白项目和 9 个基础角色。不会覆盖已有资料。")
                HStack{
                    TextField("输入名称",text:$w.newName).textFieldStyle(.roundedBorder)
                    Button("创建并切换"){w.send("create",["name":w.newName])}.disabled(w.newName.isEmpty)
                }.controlSize(.large)
            }
        }
    }
    var memoryPage:some View{
        Group{
            Plate{
                Head("读取项目摘要")
                Detail("选择项目查看四张活卡。个人资料与跨项目经验请从各自专用入口读取。")
                HStack {
                    Picker("",selection:$w.project){Text("选择项目").tag("");ForEach(w.projects,id:\.self){Text($0).tag($0)}}.labelsHidden().frame(width:260).onChange(of:w.project){_ in w.sources=[]}
                    Button("读取摘要"){w.send("brief",["project":w.project])}.disabled(w.project.isEmpty).buttonStyle(.borderedProminent)
                }
            }
            ForEach(w.sources.indices,id:\.self){i in
                let item=w.sources[i]
                Plate{
                    Head(item["path"] as? String ?? "")
                    Text(item["text"] as? String ?? "").lineSpacing(4).textSelection(.enabled)
                    if item["next_offset"] as? Int != nil{Detail("仅显示开头。继续查证时请按索引回读。")}
                    Detail("版本  "+String((item["sha256"] as? String ?? "").prefix(16)))
                }
            }
        }
    }
    var doctorPage:some View{
        let checks=w.state["checks"] as? [Obj] ?? []
        return Plate{
            Head("运行环境与可选组件")
            Detail("核心包含 Python 和 SQLite。缺少本地语义模型时可使用关键词检索。Codex CLI 与登录单独配置，存在可执行文件不代表已有额度。")
            ForEach(checks.indices,id:\.self){i in
                let item=checks[i],pass=item["ok"] as? Bool ?? false
                Divider()
                HStack{
                    Image(systemName:pass ? "checkmark.circle.fill":"minus.circle").foregroundColor(pass ? accent:.orange)
                    Text(item["name"] as? String ?? "").frame(width:140,alignment:.leading)
                    Detail(pass ? "已检测到":(item["impact"] as? String ?? "未配置"))
                }
            }
        }
    }
    var body:some View{
        HStack(spacing:0){
            menu
            VStack(spacing:0){
                HStack{
                    Text(w.page.rawValue).font(.system(size:23,weight:.semibold))
                    Spacer()
                    if w.busy {ProgressView().controlSize(.small);Text("正在处理…").foregroundColor(quiet)}
                    if w.page == .guide{
                        Button("English guide"){NSWorkspace.shared.open(resources.appendingPathComponent("Guide.en.txt"))}
                    } else if w.page == .team {
                        Button("重新连接"){w.stop();w.start()}
                    } else {Button{w.send("status")}label:{Label("刷新",systemImage:"arrow.clockwise")}}
                }.padding(.horizontal,26).frame(height:68)
                if !w.error.isEmpty || !w.info.isEmpty{
                    HStack{
                        Text(w.error.isEmpty ? w.info:w.error).foregroundColor(w.error.isEmpty ? accent:.red).textSelection(.enabled)
                        Spacer();Button("关闭"){w.dismiss()}.buttonStyle(.plain)
                    }.padding().background(.white).cornerRadius(10).padding(.horizontal,24).padding(.bottom,12)
                }
                if w.page == .team,let u=w.url {Console(url:u).id(u)}
                else if w.page == .guide{Handbook()}
                else {
                    ScrollView{
                        VStack(alignment:.leading,spacing:16){
                            switch w.page{
                            case .home:home
                            case .memory:memoryPage
                            case .move:Move(w:w)
                            case .access:Access(w:w)
                            case .doctor:doctorPage
                            case .team:Detail("正在连接本机工作台。连接失败时可使用上方的重新连接。")
                            case .guide:EmptyView()
                            }
                        }.padding(.horizontal,26).padding(.bottom,24)
                    }
                }
            }.frame(maxWidth:.infinity,maxHeight:.infinity).background(paper)
        }.frame(minWidth:1030,minHeight:680).foregroundColor(ink).tint(accent).disabled(w.busy).preferredColorScheme(.light)
    }
}
class Delegate:NSObject,NSApplicationDelegate,NSWindowDelegate{
    var window:NSWindow!
    var workspace=Workspace()
    func applicationDidFinishLaunching(_ notification:Notification){
        let path=Bundle.main.bundleURL.path
        if path.hasPrefix("/Volumes/") || path.contains("/AppTranslocation/") {
            let a=NSAlert();a.messageText="请先安装 AgentSuite"
            a.informativeText="请在访达将应用拖入“应用程序”或用户的 Applications 文件夹，从固定位置打开后再新建资料库。"
            a.runModal();NSApp.terminate(nil);return
        }
        let main=NSMenu(),appMenu=NSMenu()
        main.addItem(withTitle:"",action:nil,keyEquivalent:"").submenu=appMenu
        appMenu.addItem(withTitle:"退出 AgentSuite",action:#selector(NSApplication.terminate(_:)),keyEquivalent:"q")
        let edit=NSMenu(title:"编辑");main.addItem(withTitle:"",action:nil,keyEquivalent:"").submenu=edit
        for (label,name,key) in [("撤销","undo:","z"),("剪切","cut:","x"),("复制","copy:","c"),("粘贴","paste:","v"),("全选","selectAll:","a")]{edit.addItem(withTitle:label,action:Selector(name),keyEquivalent:key)}
        NSApp.mainMenu=main
        window=NSWindow(contentRect:NSRect(x:0,y:0,width:1270,height:830),styleMask:[.titled,.closable,.resizable,.miniaturizable],backing:.buffered,defer:false)
        window.delegate=self;window.isReleasedWhenClosed=false;window.title="AgentSuite";window.contentView=NSHostingView(rootView:Root(w:workspace))
        window.setContentSize(NSSize(width:1220,height:800));window.center()
        window.makeKeyAndOrderFront(nil);NSApp.activate(ignoringOtherApps:true)
        workspace.send("status")
    }
    func windowShouldClose(_ sender:NSWindow)->Bool {
        if workspace.busy {NSSound.beep();return false}
        return true
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender:NSApplication)->Bool {true}
    func applicationShouldTerminate(_ sender:NSApplication)->NSApplication.TerminateReply{
        if workspace.busy {NSSound.beep();return .terminateCancel}
        workspace.stop();return .terminateNow
    }
}
let delegate=Delegate()
let app=NSApplication.shared
app.setActivationPolicy(.regular);app.delegate=delegate;app.run()
