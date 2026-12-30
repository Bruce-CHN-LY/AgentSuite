"""Bounded clause routing for cause, authority, event and state questions.

Resolve roles before retrieval. All selected fields still pass the ledger's
ordinary temporal, source and conflict checks. No cause or event is synthesized.
"""
from collections import namedtuple
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from memory import MAX_FILE
import re
from ranking import normalize
from focus import Request

# The evidence requirement comes from the question, not from the top-ranked
# record. More specific literal names shadow an embedded name at the same span.
WHY = re.compile(r'为什么|为何|为啥|因何|怎么会|怎么回事|什么缘故|什么理由|怎么就|因为什么|什么依据|原因|理由|缘由|依据|因为|由于|导致')
WHO = re.compile(r'(?:谁|哪位|哪个人|何人|哪方)(?:来|负责|作出|做出)?(?:批准|审批|决定|拍板|同意|授权)|(?:批准|审批|决定|授权)人')
TIME = re.compile(r'(?:变更|调整|换人|任命|调任|生效|交接|决定|批准|停运|复工|开工|离任|到任|启用|撤换)(?:的)?(?:日期|时间|日子)|(?:发生|任命|交接|生效|决定|批准).{0,6}(?:哪天|哪日|几号|何时|什么时候)|(?:哪天|哪日|几号|何时|什么时候).{0,8}(?:任命|生效|决定|交接|批准|换人)')
EVENT = re.compile(r'发生|事件|记录显示|是否有过|是否换过|换没换|更改过|改动过|有调整|有过调整|任命过|换岗了|批准了|通过了吗|涨价了吗|有没有调整|调过价|没变过|改了吗|有改动|变更了吗|调了吗|有没有变|有无变|有过变|有变|变过|变化过|变了|调整过|变更过|换过|更换|换人|换了|变动过|被任命|才任命|是否任命|任命的|任命了|决定换|准时|实际开门|是否停运|是否开门|停运了|全天|整天|是否.{0,5}(?:调整|变更|变化)|(?:变化|变更|调整|上调|下调)了吗')
DIRECT = re.compile(r'(?:原因|依据|理由|缘由|批准人|决定人|审批人|授权人|涨幅金额|调整金额|变更金额|价差|事件|记录|任命日|生效日|交接日|批准日|决定日|调任日|(?:生效|交接|任命|变更|调任|批准|决定|停运|调价|调整|启用)(?:日期|时间))$')
REF = re.compile(r'^(?:(?>请问|请查|请|查|我想知道|帮我查|告诉我|现在|目前|只问|当日|这一天|当天|那天|今天|昨天|前天|在|截至|从|调价后|变更之后|变更后|调整后|在任的|\d{4}-\d{2}-\d{2})\s*)*$')
TAIL = re.compile(r'^(?:(?>分别|具体|目前|现在|到底|在|是|为|的|有|多少钱|多少|什么|哪天|哪一日|几号|几点|哪位|谁|何时|怎样|如何|吗|呢|呀|啊|请问|几元|\d{4}-\d{2}-\d{2})\s*)*$')
CONTEXT = re.compile(r'(?:不必|不用|不需要|不要|别)(?:再)?(?:说|解释|讨论|问|分析|讲|查|管)?(?:原因|理由|依据|过程|为什么|事件经过)')
TRANSITION = re.compile(r'(?:从|由)([0-9]+(?:\.[0-9]+)?)([^0-9，,。?]{0,5}?)(?:变成|改为|改成|调到|涨到|涨至|降到|降至|调整为)([0-9]+(?:\.[0-9]+)?)([a-zA-Z%元块]*)')
Route = namedtuple('Route', 'request links daily')
ASK_EVENT = re.compile(r'(?:发生|有无|变动|更改|调整|变更|更换|换人|交接|上调|下调|任命|停运|生效|涨价|批准|离职|离任|入职|到任|开工|复工|停工|改价|停业|调任|换岗)(?:了|过|了吗|过吗|没有|吗|么|的|了吗|日|日期|时间)$')


DATE_QUESTION = re.compile(
    r'(?:是)?(?:在)?(?:(?:什么时候|哪天|何时|哪一天)(?:被)?(任命|交接|批准|生效|离任|到任|调任)'
    r'|(任命|交接|批准|生效|离任|到任|调任)(?:是)?(?:在)?(?:什么时候|哪天|何时|哪一天))(?:的)?'
)


def literal(text, names):
    """Use longest names locally. Do not suppress a separate occurrence."""
    spans = []
    for key in names:
        field_text = normalize(key)
        pos = text.find(field_text)
        while pos >= 0:
            spans.append((pos, pos + len(field_text), key))
            pos = text.find(field_text, pos + len(field_text))
    spans.sort(key=lambda s: (s[0], -s[1]))
    keep = []
    end = -1
    for a, b, key in spans:
        if a >= end or b > end or (keep and (a,b) == keep[-1][:2]):
            keep.append((a, b, key))
            end = max(end, b)
    return list(dict.fromkeys(t[2] for t in keep))


def infer_cause(anchor, names):
    # Exact subject joins only. Two possible explanations must be disambiguated.
    if not anchor:
        return []
    base = normalize(anchor)
    choices = {base + suffix for suffix in ('原因','变更原因','调整原因','依据')}
    if base.endswith(('票价','单价','价格','售价')):
        choices.add(base[:-2] + '调价原因')
    if base.endswith(('日期','时间')):
        choices.add(base[:-2] + '原因')
    return [k for k in names if normalize(k) in choices]


def route(query, keys, prior):
    text = normalize(query.strip()).strip()
    if not (WHY.search(text) or WHO.search(text) or TIME.search(text) or
            EVENT.search(text) or ASK_EVENT.search(text.rstrip('?。!')) or
            re.search('涨幅金额|价差|交接前|变更前|调整前|是否.{0,8}(?:涨价|交接|变动|换岗|改过)|有过.{0,6}变动|换过人|什么时候.{0,8}换', text)):
        return None
    def blocked(reason):
        return Route(Request((), 1, '', reason), (), ())
    if re.search(r'(?:前|之前)(?:或|还是|和|、).{0,8}后|没选好|其中一项|还是.+原因', text):
        return blocked('ambiguous_fields')
    # Respect C20: an excluded clause must never be restored by the router.
    if prior is not None:
        if prior.problem:
            # No unresolved context from a negated or excluded field is
            # admissible as a cause/event answer.
            return blocked(prior.problem)
        keys = prior.keys
    chunks = [c.strip() for c in re.split(r'[,;!?。\n]',text) if c.strip()]
    chunks = [c for c in chunks if not CONTEXT.fullmatch(c)]
    if not chunks:
        return None
    picked, missing, links, daily = [], [], [], []
    anchor = None
    activated = False
    for chunk in chunks:
        if REF.fullmatch(chunk) or chunk in ('只说原因','只说理由','不用解释','只问原因'):
            continue
        hits = literal(chunk, keys)
        if len(hits) > 1:
            if any(DIRECT.search(k) for k in hits) and re.search('和|以及|与|、',chunk):
                # A list of named fields, not a fallback to a shorter name.
                rem = chunk
                for k in sorted(hits,key=len,reverse=True):
                    rem = rem.replace(normalize(k),'',1)
                if TAIL.fullmatch(re.sub('和|以及|与|、','',rem).strip()):
                    activated = True
                    picked.extend(hits)
                    daily.extend(k for k in hits if k.endswith(('事件', '记录')))
                    continue
            return blocked('ambiguous_fields')
        key = hits[0] if hits else None
        prefix, _, tail = chunk.partition(normalize(key)) if key else ('','',chunk)
        before, after = prefix.strip(), tail.strip()
        direct = key and DIRECT.search(key)
        if key and REF.fullmatch(before) and TAIL.fullmatch(after):
            picked.append(key)
            anchor = key
            activated |= bool(direct)
            if key.endswith(('事件','记录')):
                daily.append(key)
            continue
        if key and key.endswith(('事件','记录')) and REF.fullmatch(before) and re.fullmatch(
                r'(?:显示)?(?:当日|当天|今天|昨天)?(?:是否|有没有)?(?:停运|换人|交接|变更|开门|复工)(?:了|过)?吗?', after):
            verb = re.search('停运|换人|交接|变更|开门|复工', after)
            if not verb or not key[:-2].endswith(verb[0]):
                return blocked('missing_event')
            activated = True
            picked.append(key)
            daily.append(key)
            continue
        if after == '已知' and key:
            anchor = key
            continue
        rest = (before + after) if key else chunk
        if WHY.search(rest):
            activated = True
            # The named value may identify a subject, but not an explanation.
            anchor = key or anchor
            choices = infer_cause(anchor, keys)
            # Do not infer a relation across free-form qualifiers, or accept
            # a leading explanation supplied by the question as evidence.
            m = TRANSITION.search(rest)
            bounded = re.fullmatch(r'(?:为什么|为何|为啥|因何)(?:会|要)?(?:变了|上涨|涨价|涨了|上涨了|下调|调整|变化|变动|变更|涨了价|停运|改价|调价|改变|发生变化)?',rest)
            if len(choices)>1:
                return blocked('ambiguous_fields')
            if choices and not re.search('昨天|前天|当天|以前|上次|那次',chunk) and (bounded or (m and WHY.fullmatch(rest[:m.start()]) and not rest[m.end():])):
                picked.append(choices[0])
                links.append((choices[0], anchor, m.groups() if m else None, rest))
            else:
                missing.append('missing_reason')
        elif WHO.search(rest):
            activated = True
            # A person responsible for a field is not its approver. Only
            # resolve the exact approval role for the same decision.
            subject = key or anchor
            root = subject.removesuffix('原因') if subject else ''
            authority = [k for k in keys if root and k == root + '批准人']
            if len(authority)==1 and re.fullmatch(r'(?:是)?(?:谁|哪位)(?:批准|批准了|批准的|批准的呢)',rest):
                picked.extend(authority)
            else:
                missing.append('missing_authority')
        elif key and REF.fullmatch(before) and (date_match := DATE_QUESTION.fullmatch(after)):
            # Query for a date is distinct from asking if something occurred
            # on a supplied date. Do not substitute the effective-from date.
            activated = True
            action = date_match.group(1) or date_match.group(2)
            options = [k for k in keys if k in (key+action+'日期', key+action+'时间')]
            if len(options) == 1:
                picked.extend(options)
            elif options:
                return blocked('ambiguous_fields')
            else:
                missing.append('missing_event')
        elif TIME.search(rest) or EVENT.search(rest) or ASK_EVENT.search(rest) or re.search('变更|变动|调整|交接|任命|调任|生效|涨幅金额|价差|停运记录|换岗|涨价|改过',rest):
            activated = True
            missing.append('missing_event')
        else:
            missing.append('insufficient_match')
    if not activated:
        return None
    if len(picked) != len(set(picked)) or len(picked)>3:
        return blocked('ambiguous_fields')
    if not picked:
        return blocked(missing[0] if missing else 'insufficient_match')
    reason = missing[0] if missing else ''
    return Route(Request(tuple(picked),len(picked)+len(missing),'、'.join(picked),reason),
                 tuple(links),tuple(daily))


def applicable(ledger, route, key, state, when):
    """An active personnel record or price never proves an event or cause."""
    if key in route.daily:
        day_after = (date.fromisoformat(when) + timedelta(days=1)).isoformat() if when != '9999-12-31' else None
        for ev in state['evidence']:
            # Effective date or recording date alone does not date an event.
            daily_scope = ev['from'] == when and (re.search('当日|当天', ev['value']) or
                                                 (day_after and ev['until']==day_after))
            if not daily_scope and not re.match(re.escape(when)+r'(?:\s|当天|当日)',ev['value']):
                return 'missing_event'
            if re.search(r'不详|不确定|待查|缺失|未记录|无记录|未核实',ev['value']):
                return 'missing_event'
            if re.search(r'未|没有|无|不曾',ev['value']):
                body = ledger.m.read(ev['source'],limit=MAX_FILE,checked_files=ledger.scope)['text']
                coverage = r'覆盖\s*'+re.escape(when)+r'\s*(?:全日|全天)的完整事件记录[。.]?'
                if not any(re.fullmatch(coverage,line.strip()) for line in body.splitlines()):
                    return 'missing_event'
    for cause, field, transition, wording in route.links:
        if key != cause:
            continue
        current = ledger.lookup(field, when)
        if current['result'] != 'confirmed':
            return current['result']
        # The reason and the formal replacement must refer to the same change.
        for ev in state['evidence']:
            linked = [r for r in current['evidence'] if r['from']==ev['from'] and r['replaces']]
            if len(linked)!=1 or ev['from']=='0001-01-01':
                return 'missing_reason'
            previous = ledger.lookup(field,(date.fromisoformat(ev['from'])-timedelta(days=1)).isoformat())
            if previous['result']!='confirmed' or not any(r['id'] in linked[0]['replaces'] for r in previous['evidence']):
                return 'missing_reason'
            old = previous['value']+previous['unit']
            new = current['value']+current['unit']
            if previous['unit'] != current['unit']:
                return 'unverified_change'
            if old == new or (transition and (transition[0]+transition[1],transition[2]+transition[3])!=(old,new)):
                return 'unverified_change'
            if re.search('涨|降|下调|上调', wording):
                try:
                    lo, hi = Decimal(previous['value']), Decimal(current['value'])
                    if not lo.is_finite() or not hi.is_finite() or hi == lo or (hi > lo) != bool(re.search('涨|上调',wording)):
                        return 'unverified_change'
                except InvalidOperation:
                    return 'unverified_change'
            body = ledger.m.read(ev['source'],limit=MAX_FILE,checked_files=ledger.scope)['text']
            # A key shared by several changes is not enough. Require a bounded
            # explicit statement tying the source to this pair and date.
            binding = (r'(?:本次调整指|对应变更|本次变更指)\s*'+re.escape(ev['from'])+r'\s*'+
                       re.escape(field)+r'(?:由|从)'+re.escape(old)+r'(?:调到|变成|改为|涨至|降至)'+re.escape(new)+r'[。.]?')
            if not any(re.fullmatch(binding,line.strip()) for line in body.splitlines()):
                return 'missing_reason'
    return ''
