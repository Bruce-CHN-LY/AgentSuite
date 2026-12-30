"""Resolve a role's requested property, not just the name embedded in a query.

No values, ranking scores or candidate IDs are used to select a property.
Only a complete single relation may select a different registered key.
"""
import re
from typing import NamedTuple
from ranking import normalize

ROLES = ('负责人', '责任人', '项目经理', '组长', '联系人', '经办人')
PHONE_NAME = '电话'
FIELDS = {
    'phone': ('联系' + PHONE_NAME, PHONE_NAME + '号码', PHONE_NAME),
    'mobile': ('手机号码', '手机号', '手机'),
    'boss': ('直属上级', '直接上级', '直属领导', '直接领导'),
    'report': ('汇报对象', '汇报关系人'),
    'shift': ('代班人', '替班人', '代班人员', '替班人员'),
}
HINTS = {
    'phone': '请核对这名人员的联系电话，不能用姓名代替号码。',
    'mobile': '请核对这名人员的移动号码记录。',
    'boss': '请核对这名人员的直属上级记录。',
    'report': '请提供这名人员向谁汇报的正式记录。',
    'shift': '请核对所问日期的代班人员和当日排班记录。',
    'other': '请明确最终要查询的属性，并提供该属性对应的登记依据。',
}

class Target(NamedTuple):
    field: str
    key: str = ''

def flat(s):
    return re.sub(r'[ \t]+', '', normalize(s).strip())

# Assignment to a shift requires evidence for that day, not an open-ended
# identity record or even a different day's roster.
def supported(target, state, day):
    if state['unit']:
        return False
    if target.field in ('phone','mobile'):
        return bool(re.fullmatch(r'(?=(?:[^0-9]*[0-9]){3})[+0-9() -]{3,32}(?:(?:转|ext\.?)\d{1,8})?',
                                 normalize(state['value'])))
    if target.field=='shift':
        from datetime import date, timedelta
        start = date.fromisoformat(day)
        return start < date.max and all(r['from']==day and
            r['until']==(start+timedelta(days=1)).isoformat() for r in state['evidence'])
    return True

PREFIX = r'(?:请问|麻烦问一下|帮我查一下|请查|查一下|我想知道|请告诉我|今天)?'
ENDING = r'(?:呢|呀|啊)?[?。!]?'
WHO = r'(?:是|叫)?(?:谁|哪位|什么名字|什么|啥名字)'
PHONE = r'(?:是|为)?(?:多少|什么|几号|多少号)'
# Direct noun phrases and bounded predicates. The grammatical subject must
# match the complete role key, not a shortened name or a neighbouring role.
PREDICATES = {
    'report': r'(?:要|应该|需要)?(?:向|跟|给|对)(?:谁|哪位)(?:汇报|报告)(?:工作|进度)?',
    'shift': r'(?:今天|当日|当天)?(?:请假|休假|不在|缺勤)?[,;]?(?:今天|当日|当天)?(?:由)?(?:谁|哪位)(?:来|在)?(?:代班|替班|顶班|替[他她]当班|替[他她]值班|接替[他她])',
}
# These patterns are vetoes only. They cannot grant a ledger answer.
CUES = {
    'shift': r'代班|替班|顶班|代岗|替岗|代值|代替|接替|顶替|接手|谁.{0,6}(?:当班|值班|替[他她]|顶[他她])|(?:谁|哪位)来替',
    'report': r'汇报对象|(?:向|对|跟|给)(?:谁|哪位).{0,6}(?:汇报|报告)|汇报给谁|跟谁报|对谁负责',
    'boss': r'上级|上司|上头|上层领导|直属领导|直接领导|归谁管|由谁管|谁管[他她]',
    'mobile': r'手机',
    'phone': r'电话|座机|联络号码|联系号码|联系方式|怎么联系|如何联系|怎么联络|打哪个号',
    'other': r'邮箱|邮件地址|微信|工号|部门|住址|办公地点|地址|下属|助理|秘书|年龄|职务|职位|性别|履历|工资|薪资|工作内容|负责什么|在哪|何时|哪天|几点|多久|(?:的|其)[^,;?]{1,16}(?:是谁|是哪位|是多少|叫什么|是什么)',
}
NAME = r'(?:姓名|名字|名讳|称呼|全名|名儿|姓氏)'
IDENTITY = re.compile(r'(?:的)?'+NAME+r'(?:是|叫)?(?:谁|哪位|什么|多少|啥|叫什么)?'+ENDING)
EXCLUDE = re.compile(r'^(?:(?:我|请)?(?:不要|不用|不问|不查|不看|忽略|别报|别给|不是问|排除).+|.+(?:不用说|不用查|不用报|不需要|先不看))$')

def _relation(tail):
    for field, terms in FIELDS.items():
        ask = PHONE if field in ('mobile','phone') else WHO
        if re.fullmatch(r'(?:的)?(?:'+'|'.join(terms)+r')(?:'+ask+r')?'+ENDING,tail):
            return field
    for field, pat in PREDICATES.items():
        if re.fullmatch(pat+ENDING,tail):
            return field
    return None

def _role(key):
    # Preserve internal whitespace and model delimiters in registered names.
    return next((r for r in ROLES if key.endswith(r) and len(key)>len(r)),None)

def _answer_key(role, field, keys):
    names={normalize(role)+link+term for link in ('','的') for term in FIELDS[field]}
    hits=[k for k in keys if normalize(k) in names]
    return hits[0] if len(hits)==1 else ''

# Mentioning a channel as the purpose of an explicit identity question
# does not request a second fact. Apply exemptions to whole clauses only.
PURPOSE = re.compile(r'(?:我好|方便我|以便我|我想|我准备|我要|我得|我需要)(?:给[他她]|跟[他她])?(?:打个?电话|发邮件|联系|汇报工作)(?:给?[他她]|一下|沟通)?')
DROP = re.compile(r'(?:那个|这个)?(?:电话|号码|联系方式|手机|邮箱|上级|汇报对象)(?:就)?(?:不用|不必|不要|先不)(?:给我|给|查|报|说|提供|看)?(?:了)?')
NAME_ASK = re.compile(r'(?:[他她]的?)?(?:的)?(?:姓名|名字|全名)?(?:是)?(?:谁|哪位|什么名字|叫什么(?:名字)?|怎么称呼)')

def _separate_list(tail,role,matches):
    # Do not attribute another named field's suffix to the first one.
    rest=tail
    for other in sorted((n for n in matches if n!=role),key=len,reverse=True):
        rest=re.sub(r'(?:和|与|、|以及|,)'+re.escape(flat(other)), '',rest,count=1)
    return rest!=tail and bool(re.fullmatch(r'(?:分别)?(?:是)?(?:多少|什么|谁|哪位)?',rest))

def resolve(query, keys, matches, allow_selection):
    roles=[k for k in matches if _role(k)]
    if not roles or query.strip() in keys:
        return None
    q=normalize(query.strip())
    # Do not infer from excluded clauses. In particular, "不用电话，只问
    # 某某负责人是谁" must remain a request for a name.
    parts=[c.strip() for c in re.split(r'[,;。!?\n]',q) if c.strip()]
    active=','.join(c for c in parts if not (EXCLUDE.fullmatch(c) or DROP.fullmatch(flat(c))))
    for role in roles:
        suffix=_role(role)
        obj=normalize(role[:-len(suffix)])
        pattern=re.escape(obj)+r'[ \t]*(?:的[ \t]*)?'+suffix
        # The older matcher also permits fillers and folded subject aliases.
        # A loose span is only used for vetoes; never to select another key.
        found=list(re.finditer(pattern,active))
        if not found and len(roles)==1:
            found=list(re.finditer(re.escape(suffix),active))
        if not found:
            continue
        parsed=re.fullmatch(PREFIX+pattern+r'(?P<tail>.*)',q)
        if parsed and allow_selection and len(roles)==1:
            field=_relation(flat(parsed['tail']))
            if field:
                key=_answer_key(role,field,keys)
                if key and all(k in (role,key) for k in matches):
                    return Target(field,key)
                return Target(field)
        # Outside the simple grammar, distinguish the role from an attribute
        # or another person requested through it. Never infer a new key here.
        for m in found:
            left=active[:m.start()].rsplit(',',1)[-1]
            right=active[m.end():]
            tail=flat(right)
            if len(matches)>1 and _separate_list(tail,role,matches):
                continue
            if re.search(r'(?:谁|哪位)(?:来|在|能|要)?(?:给|为)?(?:代替|接替|替|顶替)$',flat(left)) or (
                    re.search(r'(?:替|代替|接替|顶替)$',flat(left)) and re.search(r'当班|值班|代班|上班',tail)):
                return Target('shift')
            if re.search(r'(?:向|给|跟)$',flat(left)) and re.search(r'汇报|报告',tail):
                return Target('report')
            if re.search(r'(?:打哪个号码给|打什么电话给|怎么联系|如何联系|联系方式是|联系电话是|电话是)$',flat(left)):
                return Target('phone')
            first,sep,rest=tail.partition(',')
            if sep and NAME_ASK.fullmatch(first) and all(PURPOSE.fullmatch(c) for c in rest.split(',')):
                continue
            if sep and DROP.fullmatch(first) and re.fullmatch(r'(?:我)?(?:只)?(?:想知道|想问|查|问)?'+NAME_ASK.pattern,rest):
                continue
            if IDENTITY.fullmatch(tail):
                continue
            if re.fullmatch(r'(?:的)?(?:姓名|名字|全名)?(?:是)?(?:谁|哪位|什么名字|叫什么|怎么称呼)?',tail):
                if not re.search(r'(?:号码|邮箱|上级|上司|电话)(?:是|[:：])?$',flat(left)):
                    continue
            # An independently named second field must keep its existing
            # multi-field checks. An explicit name subquestion may also be
            # retained in verified_context when the rest is unresolved.
            if ',' in right and re.fullmatch(r'(?:的)?(?:名字|姓名)?(?:是谁|是哪位|叫什么|怎么称呼)',flat(right.split(',')[0])):
                if not allow_selection or len(matches)>1:
                    continue
            for field,pattern_ in CUES.items():
                if re.search(pattern_,tail):
                    return Target(field)
            if re.search(r'(?:联系电话|电话|邮箱|直属上级)(?:是|属于|[:：])?$',flat(left)):
                return Target('other')
    return None
