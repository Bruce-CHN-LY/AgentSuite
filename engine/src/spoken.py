"""Single-field recovery for unanswered questions. Never consumes ranked values."""
import re
from datetime import date
from typing import NamedTuple
from ranking import normalize
from scope_rules import HINT

# Full attribute tails, including dimensions where the wording implies a unit.
TAILS = {
    '试用版本': r'是多少|是哪一版|是什么|是哪版',
    '社区版本': r'是多少|是哪一版|是什么|是哪版',
    '保修期限': r'是多少|是几年|是多久|是多少年',
    '采样频率': r'是多少(?:赫兹|hz)?|是多高|有多高|多高',
    '最大充电电流': r'是多少(?:安培|安|a)?|有多少(?:安培|安|a)?',
    '最大放电电流': r'是多少(?:安培|安|a)?|有多少(?:安培|安|a)?',
    '推荐充电电流': r'是多少(?:安培|安|a)?',
    '发货日期': r'是哪天|是哪一天|是几号|是多少',
    '负责人': r'是谁|是哪位|谁|是哪位负责人',
    '乘客上限': r'是多少(?:人)?|是几人',
}
UNITS = {'保修期限': ('年',), '采样频率': ('hz','赫兹'), '乘客上限': ('人',),
         '最大充电电流': ('a','安培','安'), '最大放电电流': ('a','安培','安'),
         '推荐充电电流': ('a','安培','安')}
SPACE = r'[ \t]{0,5}'
GAP = r'(?:[ \t]{1,5}|[ \t]{0,5}的[ \t]{0,5})'
INTRO = r'(?:请问|麻烦问一下|帮我查一下)?' + SPACE
END = r'(?:呢|呀|啊)?[?。!]?'
# Only a whole registered order name can account for an internal scope token.
# Any further scope outside the captured name disqualifies this fallback.
ALTERNATIVES = {
    '发货日期': ('出货日期', '计划发货日期', '实际发货日期'),
    '试用版本': ('试用软件版本','试用版版本'),
    '保修期限': ('质保期','保修期','质保期限'),
    '最大充电电流': ('充电电流上限','最高允许充电电流'),
    '最大放电电流': ('放电电流上限','最高允许放电电流'),
    '推荐充电电流': ('建议充电电流',),
    '关闭时间': ('闭馆时间','关门时间'),
}

class Choice(NamedTuple):
    key: str
    attr: str
    scope_text: str

def compatible(choice,state):
    unit = normalize(state['unit'])
    if choice.attr in UNITS:
        return unit in UNITS[choice.attr] and bool(re.fullmatch(r'[0-9]+(?:[.][0-9]+)?',state['value']))
    if unit:
        return False
    if choice.attr == '发货日期':
        try:
            return date.fromisoformat(state['value']).isoformat()==state['value']
        except ValueError:
            return False
    if choice.attr == '关闭时间':
        return bool(re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',state['value']))
    return True

def forms(attr):
    if attr in TAILS:
        yield '{obj}'+GAP+attr+'(?:'+TAILS[attr]+')?'
    yield from relations(attr)

def resolve(query,keys):
    q=normalize(query.strip())
    if len(q)>180 or re.search(r'[\r\n]',q):
        return None
    # Keep the entire catalogue for collisions, including keys outside top 3.
    by_name={}
    for key in keys:
        by_name.setdefault(normalize(key),[]).append(key)
    hits=set()
    for name,originals in by_name.items():
        for attr in (*TAILS,'关闭时间'):
            if not name.endswith(attr):
                continue
            obj=name[:-len(attr)]
            if (len(obj)<2 or obj.strip()!=obj or obj not in q
                    or re.search(r'[,;!?。/、]|(?:别问|不要|不是|忽略|为什么|改查|只问|还是|或者|分别)',obj)):
                continue
            if HINT.search(obj) and not (attr=='发货日期' and obj.endswith('订单')
                                       and len(obj)>2 and not HINT.search(obj[:-2])):
                continue
            for form in forms(attr):
                pattern=INTRO+form.replace('{obj}',r'(?P<obj>'+re.escape(obj)+')')+END
                m=re.fullmatch(pattern,q)
                if not m:
                    continue
                # Retain all text around the exact object span. No external
                # scope can be removed, and no partial clause is accepted.
                outside=q[:m.start('obj')]+q[m.end('obj'):]
                if HINT.search(outside):
                    return None
                scope_text=outside if obj.endswith('订单') else query
                # A synonym already present under its own name may have
                # a different contractual meaning. Never choose by score.
                if any(obj+other in by_name for other in ALTERNATIVES.get(attr,())):
                    return None
                for key in originals:
                    hits.add(Choice(key,attr,scope_text))
    return next(iter(hits)) if len(hits)==1 else None

# Surface relations are deliberately directional and typed. Nothing here
# removes an unrecognised modifier or lets an answer supply the subject.
def relations(attr):
    s=SPACE
    who='{obj}'
    obj=who+s
    if attr=='试用版本':
        version=r'哪(?:一)?版'
        yield r'(?:咱们|我们)?(?:拿|用)'+version+s+obj+r'(?:做|来做|进行)试用'
        yield r'(?:这轮|这次)?试用(?:选用|用)?的是'+version+s+who
        yield r'(?:这轮|这次)?试用(?:选用|用)?的'+s+obj+r'(?:软件)?(?:(?:版本|版次)是(?:什么|哪一版|哪版)|是(?:哪一版|哪版))'
    elif attr=='保修期限':
        yield obj+r'(?:买来以后|买来后|购买后)?(?:能|可以)?享受(?:几|多少)年的(?:质保|保修)'
    elif attr=='采样频率':
        yield obj+r'(?:一秒|每秒|每秒钟)采样(?:几|多少)次'
    elif attr in ('最大充电电流','最大放电电流'):
        direction=attr[2:4]
        bound=r'(?:上限(?:是)?|最高允许(?:到)?|最多允许(?:到)?)'
        amp=r'(?:安培|安|a)'
        yield obj+direction+'电流'+bound+'多少'+amp+'?'
        yield obj+direction+r'(?:最多|最高)允许(?:到)?多少'+amp
        yield r'给'+obj+direction+r'(?:时)?'+s+r',?'+s+'电流'+bound+'多少'+amp+'?'
    elif attr=='推荐充电电流':
        yield obj+r'充电(?:建议|推荐)用多少(?:安培|安|a)'
    elif attr=='发货日期':
        yield obj+r'(?:哪天|哪一天|几号)(?:发货|出货)'
    elif attr=='关闭时间':
        yield obj+r'几点(?:钟)?闭馆'
        yield obj+r'(?:啥时候|什么时候)闭馆,几点(?:钟)?'
