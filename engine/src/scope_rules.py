"""Conservative query-side scopes. Only evidence bound to the requested field counts."""
import re
from memory import MAX_FILE
from ranking import normalize

# Scope terms must be outside the matched name. A client location is not
# necessarily the geography of the order.
HINT = re.compile(r'合同|协议|条款|批次|订单|环境|渠道|特供|经销|直营|分销|代理|直销|零售|批发|海外|境外|境内|国内|内地|国外|高温|低温|常温|普通版|基础版|标准版|移动版|桌面版|专业版|企业版|特约|[甲乙丙丁]方|适用')
UNCLEAR = re.compile(r'(?:我|我们|客户)(?:签订?|订|买)(?:的|了).{0,6}(?:合同|协议|批次|订单)|(?:这|那|该|本)(?:个|份|一份)?(?:合同|协议|批次|订单)|哪(?:一)?(?:份|个|类)合同')
IGNORE = re.compile(r'^(?:请)?(?:不用查|不要查|不考虑|不问|不查|忽略|排除).+|.+(?:不用查|不需要查|不用管|不用问)$')
LIST = re.compile(r'和|与|、|以及')
PAIR = re.compile(r'(?:在|对|按)(.{1,40}?)(?:下|中|里|时)?分别(?:是|为)?')
END = re.compile(r'(?:下|里|中|时|的|内)?(?:是|为|有)?(?:几年|多少年|多少|几天|多久|多少天|多少钱|多少元|什么|吗|呢|几元)?[吗呢]?$')

def compact(text):
    return re.sub(r'\s+','',normalize(text))

def clean(term):
    term = re.sub(r'^(?:(?:请问|请查|只问|只查|请|我想知道|查一下|查|按|对于|针对|在|也适用于?|适用于?))+','',term)
    term = re.sub(r'(?:里|中|下|时)?的$','',term)
    term = END.sub('',term)
    return term.removesuffix('里').removesuffix('中')

def clauses(query):
    for s in re.split(r'[,。;!?]',compact(query)):
        if s and not IGNORE.fullmatch(s):
            yield re.sub(r'^.{0,14}客户(?:想了解|想问|咨询|想知道)','',s)

def shared(query,matches):
    """A single named field can carry two separately requested scopes."""
    if len(matches)!=1:
        return ()
    key = compact(next(iter(matches)))
    q = compact(query)
    if key not in q:
        return ()
    head,tail = q.split(key,1)
    m = PAIR.search(tail)
    if not m or HINT.search(head) or not HINT.search(m[1]):
        return ()
    terms = LIST.split(m[1])
    if len(terms)!=2 or not all(terms):
        return ()
    a,b=terms
    if re.fullmatch('[甲乙丙丁]方',a) and b.endswith('合同'):
        a+='合同'
    return (a,b)

def required(query,key,matches):
    name = compact(key)
    terms=[]
    for clause in clauses(query):
        if name not in clause:
            if len(matches)==1 and HINT.search(clause):
                terms.append(clause)
            continue
        before,after=clause.split(name,1)
        if len(matches)>1:
            before=LIST.split(before)[-1]
            after=LIST.split(after)[0]
        for s in (before,after):
            if HINT.search(s):
                terms.append(clean(s))
    return terms

def labels(doc,quote):
    # No inheritance across unrelated entries or sections.
    lines=[x.strip() for x in doc.splitlines() if x.strip()]
    if lines.count(quote)!=1:
        return set()
    if sum(bool(re.search(r'(?:已确认|已生效|已验收|正式采用|已上线|approved|confirmed).*[=:：为]',x)) for x in lines)>1:
        return set()
    found=set()
    for raw in lines:
        if raw==quote:
            continue
        s=compact(raw).rstrip('。.')
        if re.search('不适用|不含|除外|排除|不包含|不再|已取消|失效|已撤销',s):
            return set()
        for part in re.split('[,;。]',s):
            m=re.fullmatch(r'(?:适用范围[:为]|(?:明文|只|仅)?适用于?|包含|包括|本条是)([^,;。]{1,45}?)(?:备案)?',part)
            if m:
                found.add(m[1])
            elif (m:=re.fullmatch(r'(.{1,40}?)(?:专用|清单|备案)',part)):
                found.add(m[1])
            elif re.fullmatch(r'[^,;。]{1,30}(?:订单|合同|渠道|环境|批次)',part):
                found.add(part)
    return found

def supported(ledger,state,term):
    if not term or UNCLEAR.search(term):
        return False
    for row in state['evidence']:
        doc=ledger.m.read(row['source'],limit=MAX_FILE,checked_files=ledger.scope)['text']
        known=labels(doc,row['quote'])
        # Abbreviate only unambiguous channel names, never a geography,
        # year, batch or contract party.
        if term not in known and not (term in ('直营','经销','直销','分销','代理') and term+'渠道' in known):
            return False
    return True
