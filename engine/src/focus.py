"""Bounded, clause-level targeting for Chinese contrastive requests.

This module has no access to values, evidence or dates. It can only select
catalogue keys, leave holes, or ask for clarification. Unmarked queries keep
the original retrieval path.
"""
from collections import namedtuple
import re
from ranking import normalize, _ATTRIBUTES

Request = namedtuple('Request', 'keys count text problem')

# Longer, direction-specific names must win before general suffixes.
ATTRS = sorted(set(_ATTRIBUTES) | set("""
最大充电电流 最大放电电流 推荐充电电流 推荐放电电流 最大电流 充电电流 放电电流
最大充电电压 最大放电电压 充电电压 放电电压 充电功率 放电功率 峰值功率 额定功率
充电上限 放电上限 电池容量 电池重量 电池电压 标称容量 额定容量
保修期限 保修期 质保期 维修费用 维修期限 发货日期 到货日期 签收日期 交付日期
生产日期 交接日期 上线日期 采购价格 销售价格 批发单价 零售单价
项目经理 负责人 地址 邮箱 电话
试用版本 安装版本 社区版本 软件版本 联系人
""".split()), key=lambda a:(-len(a),a))

NEG = re.compile(
    r'^(?:请)?(?:我)?(?:也)?(?:不要查|不要报|不要|不是问|不是要|不是|不问|不查|'
    r'别报|别给|别提|别查|别看|不用查|不用报|不用说|不用|忽略|排除|不看|知道|已知|不需要)'
)
TRAIL = re.compile(r'(?:就)?(?:不用说|不用查|不用报|不需要|先不看)$')
PRESENT = re.compile(
    r'(?:再)?(?:解释|说明|原因|说原因|解释原因|省略单位|省略|加单位|换算|展开|详细说明|'
    r'赘述|分点|列表|表格|加解释|重复|啰嗦|给原因|带单位|只给数字|长篇大论)'
)
PREFIX = re.compile(
    r'^(?:(?:请问|请|我|现在|分别|想|只|再|帮我|麻烦|改|就|要|需要)*'
    r'(?:查询|查|看|问|告诉我|给我|报|了解)(?:一下)?(?:的是)?|'
    r'(?:我)?(?:要的是|想要的是|需要的是|要看的是|关心的是)|而是|是)'
)
END = re.compile(
    r'(?:分别|现在|目前|到底)?(?:是多少人|是多少年|是多少天|是多少|是什么|是哪天|'
    r'是几点|有多少|多少|几年|几号|是哪位|是谁|呢|吗|呀|啊|吧)$'
)
TRIGGER = re.compile(r'不要|不用|不问|不是|不查|别[查看给报提]|不看|忽略|排除|不需要|已知|我知道|算了|改查|改问|改看')
SPLIT = re.compile(r'[，,；;。？！?!\n]+')
LIST = re.compile(r'以及|还有|、|和|与')
QUOTES = '“”‘’「」『』"'


def tidy(s):
    return s.strip().strip(QUOTES).strip()


def split_attr(s):
    for attr in ATTRS:
        if s.endswith(attr):
            return s[:-len(attr)].removesuffix('的'), attr
    return s, ''


def clauses(text):
    if not TRIGGER.search(text):
        return None
    # Only split strong focus markers. Keep "我只问" together.
    text = re.sub(r'(?<=[^我\s,;!?])(?=而是|改查|改问|改看|只查|只问|只看)', ',', text)
    discarded, wanted = [], []
    for chunk in SPLIT.split(text):
        s = tidy(chunk)
        if not s:
            continue
        if s in ('请问', '麻烦了', '谢谢', '谢谢你', '麻烦查一下'):
            continue
        if s in ('算了', '改口', '说错了', '说错了重来'):
            discarded.extend(wanted)
            wanted = []
            continue
        if re.match(r'^(?:我)?改(?:查|问|看)', s):
            discarded.extend(wanted)
            wanted = []
        marker = NEG.match(s)
        # A negative question about a value is not necessarily an exclusion.
        if s.startswith('不是') and s.endswith('吗') and not wanted:
            wanted.append(s)
        elif marker and not s.startswith(('不是说', '是不是', '不是吗')):
            item = tidy(s[marker.end():])
            if not PRESENT.fullmatch(item) or item == '原因' and not s.endswith('说原因'):
                discarded.append(item)
        elif TRAIL.search(s):
            discarded.append(tidy(TRAIL.sub('', s)))
        else:
            wanted.append(s)
    # Without a new request, a known fact stated as a question is not
    # evidence that another target was selected.
    if not wanted and text.startswith(('我知道', '已知')) and text.endswith(('吗?', '吗')):
        return None
    return (discarded, wanted) if discarded else None


def targets(wanted, catalogue):
    for w in wanted:
        target = w if w in catalogue or END.sub('', w) in catalogue else tidy(PREFIX.sub('', w, count=1))
        # Avoid splitting names containing 和 or 与 if the whole key exists.
        if target in catalogue or END.sub('', target) in catalogue:
            yield target
        else:
            yield from (tidy(x) for x in LIST.split(target) if x.strip())


def current_limit(obj, direction, inherited, catalogue):
    # "上限" alone does not tell us which physical quantity is meant.
    # Permit an ellipsis only when the contrast names current explicitly
    # and the destination has no competing limit.
    current = '最大' + direction + '电流'
    if inherited != current:
        return None
    candidates = {direction + '上限'}
    for suffix in ('电流', '电压', '功率'):
        candidates.update(('最大' + direction + suffix, direction + suffix + '上限'))
    if any(obj + k in catalogue for k in candidates - {current}):
        return None
    return current


def plan(query, keys):
    parsed = clauses(normalize(query))
    if parsed is None:
        return None
    discarded, wanted = parsed
    catalogue = {}
    for key in keys:
        catalogue.setdefault(normalize(key), []).append(key)
    prior = [split_attr(d.removesuffix('的')) for d in discarded]
    owners = {a for a, b in prior if a}
    attrs = {b for a, b in prior if b}
    owner = next(iter(owners)) if len(owners) == 1 else ''
    inherited = next(iter(attrs)) if len(attrs) == 1 else ''
    excluded = {a + b for a, b in prior if b}
    bare = {a for a, b in prior if a and not b}
    parts = list(targets(wanted, catalogue))
    ambiguous = Request((), len(parts), '', 'ambiguous_target')
    if not parts or len(parts) > 3 or any(not x for x in discarded):
        return ambiguous
    found, terms = [], []
    for raw in parts:
        s = raw if raw in catalogue else tidy(END.sub('', raw))
        if not s or re.search('另一个|另一款|其他|其它|还是|或者|谁的|其中|那款|哪个', s):
            return ambiguous
        # Whole target only. Do not drop extra qualifiers to force a hit.
        if s not in catalogue:
            s = re.sub(r'(?:的)?归谁管$', '负责人', s)
            if inherited in ('负责人', '联系人', '项目经理') and s.endswith('那位'):
                s = s[:-2].removesuffix('的') + inherited
        obj, attr = split_attr(s)
        if s in catalogue:
            if inherited and s + inherited in catalogue:
                return ambiguous
            canonical = s
        elif attr:
            if not obj:
                if not owner:
                    return ambiguous
                obj = owner
            if attr in ('充电上限', '放电上限'):
                attr = current_limit(obj, attr[:2], inherited, catalogue)
                if not attr:
                    return ambiguous
            canonical = obj + attr
        else:
            if inherited and s + inherited in catalogue:
                obj, attr = s, inherited
            canonical = obj + attr
        if canonical in excluded or canonical in bare or obj in bare:
            return ambiguous
        if attr and obj:
            owner = obj
        elif not attr:
            # An unrecognized clause is not a reliable subject for the next.
            owner = ''
        terms.append(canonical)
        hits = catalogue.get(canonical, ())
        if len(hits) > 1:
            return ambiguous
        found.extend(hits)
    if len(set(found)) != len(found):
        return ambiguous
    problem = 'missing_target' if len(found) < len(parts) else ''
    return Request(tuple(found), len(parts), '、'.join(terms), problem)
