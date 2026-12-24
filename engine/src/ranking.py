"""Local lexical ranking and a separate synthetic experience-ranking benchmark."""
from collections import Counter
import heapq
import math
import re
import unicodedata

# Phrase folds expand retrieval. They never make an isolated word authoritative.
_PHRASES = """费用 价钱 多少钱 花多少 花费 收费 价格
单价 每件多少钱 每个多少钱 每个几块
预算 经费上限 经费额度
重量 多重 有多重 重量是多少
承重 能承受多重 最多能装多重 载重量 载重上限
尺寸 大小 规格尺寸
长度 多长 长多少
宽度 多宽 宽多少
高度 多高 高多少
数量 几个 多少个 有几个 有多少个 数目
人数 多少人 几个人 几人
容量 能装多少 容积
颜色 什么颜色 啥颜色 色彩
材料 用料 材质 什么材料
地点 在哪里 在哪儿 在哪 哪儿 位置 什么地方 地点在哪 地址
时间 何时 几点 什么时候 哪个时间 时段
日期 哪天 哪一天 几号 哪一日
时长 需要多久 得多久 持续多久 多长时间 耗时 用时
频率 多长时间一次 多久一次 多久做一次 多久检查一次 间隔 周期
期限 有效期 截止期限
截止时间 最晚几点 几点截止 截至几点
开放时间 几点开门 开门时间 营业开始时间
关闭时间 几点关门 关门时间 闭馆时间 闭园时间
开始时间 几点开始 开始时刻
结束时间 几点结束 结束时刻
负责人 谁负责 由谁负责 谁来负责 谁在负责 责任人 负责的人 归谁管
联系方式 怎么联系 联系办法
方式 办法 方法 怎么做 途径
发货 配送 出货 运输
保存 存储 留存 存放
目录 文件夹
上限 最高限制 最大值 最大允许值 封顶值
下限 最低限制 最小值
阈值 门槛 临界值
复测 重新测试 再测
检查 检验 检测
验收 查收
采购 购买 购入
包装 外包装
退款 退钱 退费
维修 修理 修复
故障 异常 故障现象
原因 缘故 为什么
阻塞原因 卡在哪里 卡在哪 卡在什么地方 阻碍
下一步 接下来做什么 下面做什么 接下来干什么 下一项工作
待办事项 剩余工作 还有什么事没做完 待完成事项
版本 版次 哪一版
交付 提交成果
备份 备份副本
电梯 升降梯
访客 外来人员
通行证 通行卡
除霜 化冰"""
_ALIASES = {}
for _line in _PHRASES.splitlines():
    _head, *_rest = _line.split()
    _ALIASES.update(dict.fromkeys(_rest, _head))
_PAT = re.compile('|'.join(map(re.escape, sorted(_ALIASES, key=len, reverse=True))))
_WORDS = re.compile(r'[\u3400-\u9fff]+|[a-z0-9]+|[^\W_]+')
_ATTRIBUTES = sorted(set(_ALIASES.values()), key=lambda s: (-len(s), s))
_FILL = re.compile(r'一般|通常|目前|现在|到底|需要|请问|具体|安排在|用的|来的|来了|应该|的|是|要|在')

# These hints can propose records but cannot authorize a ledger answer.
_HINTS = (
    (r'下雨|接雨|收集雨|雨天', '雨水 集雨'),
    (r'多少升|几升|能装多少|能盛多少|能存多少', '容量 容积'),
    (r'扫码枪|条码枪|读码器|扫条码', '扫描器 扫码'),
    (r'手里|手拿|手持式', '手持'),
    (r'满电|电充满|充满', '充电'),
    (r'多久|多长时间', '时长'),
    (r'退订|取消.{0,8}(?:预定|预订|预约)|取消订单', '退订 取消 退款'),
    (r'免收|不扣|不会扣|扣费|违约金', '规则 政策 费用'),
    (r'备胎|备用胎', '备用 轮胎'),
    (r'停下|停工|没法继续', '阻塞 暂停'),
    (r'做到哪|进展到|到哪一步', '进度'),
)

def _spoken(text):
    """Normalize bounded question constructions without dropping arbitrary gaps."""
    text = re.sub(r'(?:最后|最晚)一班([车船])', r'末班\1', text)
    text = re.sub(r'(何时|几点|什么时候)(发车|出发|到站|返程|开船)', r'\2时间', text)
    text = re.sub(r'安排在(哪一天|哪天|几号)', '日期', text)
    text = re.sub(r'(?:早上|上午|清晨)(?=几点开门)', '', text)
    text = re.sub(r'(?:晚上|傍晚)(?=几点关门)', '', text)
    text = re.sub(r'(?:用的什么东西|(?:用|拿)什么做的|什么材质)', '材料', text)
    text = re.sub(r'进展到哪(?:一步)?|做到哪(?:一步)?|完成到哪', '进度', text)
    text = re.sub(r'(?:隔|每隔)?多久([\u4e00-\u9fff]{1,2})一次([肥水油蜡药枝漆])', r'\1\2频率', text)
    text = re.sub(r'多久换一次', '更换频率', text)
    text = re.sub(r'多久(检查|巡检|保养|维护|清洗|更换|消毒|校准|浇水)一次', r'\1频率', text)
    text = re.sub(r'(?:把电充满|充满电|充电)(?:得等|要等|需要|要|得)?(?:多久|多长时间)', '充电时长', text)
    text = re.sub(r'(?:最多)?能(?:装|盛|存|容纳)(?:多少|几)升', '容量', text)
    text = re.sub(r'(?:还剩|还有)?(?:几|多少)(?:条|个|只)(备胎|备用胎)', '备用轮胎数量', text)
    text = re.sub(r'(?:手里那台|手拿的|手持式)(?:扫码枪|条码枪)', '手持扫描器', text)
    return text

def normalize(text):
    return unicodedata.normalize('NFKC', text).casefold()

def fold(text):
    return _PAT.sub(lambda m: _ALIASES[m[0]], text)

def tokens(text):
    for piece in _WORDS.findall(text):
        if len(piece) > 1 and '\u3400' <= piece[0] <= '\u9fff':
            for i in range(len(piece) - 1):
                yield piece[i:i+2]
        else:
            yield piece

def terms(text):
    yield from tokens(text)
    expanded = fold(text)
    if expanded != text:
        yield from tokens(expanded)

def contains(text, field):
    if field.isascii() and field:
        return bool(re.search(r'(?<![a-z0-9_])' + re.escape(field) + r'(?![a-z0-9_])', text))
    return bool(field) and field in text

# Parse a whole request into a named subject and a supported relation.
# Never infer a subject from whichever record happens to rank first.
_RELATIONS = (
    (('材料', '材质', '用料'), r'(.+?)(?:是)?(?:拿|用)(?:什么|啥)(?:材料)?(?:制成|做)(?:的)?'),
    (('颜色', '色彩'), r'(.+?)(?:弄成|漆成|刷成|涂成|用|是)(?:什么|啥)颜色'),
    (('负责人', '责任人'), r'(.+?)(?:这边|那边|现在)?(?:归谁管|谁来管|谁负责|由谁负责)'),
    (('保修期', '保修期限', '质保期'), r'(.+?)(?:坏了)?(?:多久|多少年)(?:之内|以内|内)(?:给|能|可以)?免费(?:修理|维修|修)'),
    (('保修期', '保修期限', '质保期'), r'(.+?)(?:能|可以)?(?:保修|质保)(?:多久|几年|多长时间)'),
    (('报名费', '报名费用'), r'(?:报名参加|报名|参加)(.+?)(?:报名)?(?:得|要|需要)?(?:交|付)(?:多少钱|多少报名费)'),
    (('乘客上限', '核载人数', '载客量'), r'(.+?)(?:一趟|一次)?(?:最多|至多)(?:能|可以)?(?:坐|载|搭载)(?:多少人|几个人)'),
    (('预约退订规则', '预约退改规则'), r'(.+?)(?:约好了不去|预约后不去|预约后要退订)[，,]?(?:最迟)?(?:得|要|需要)?提前几天(?:说一声|通知|退订)'),
    (('充电时长', '充电时间'), r'(.+?)(?:从没电到充满|充到满电)(?:要|得|需要)?(?:多久|几小时)'),
)

def interpret(query):
    text = re.sub(r'^(?:请问|麻烦问一下|帮我查一下|你还记得|还记得|帮我确认一下)', '', normalize(query).strip())
    text = re.sub(r'[了呢呀啊嘛吗?。！! ]+$', '', text)
    fields = set()
    for relations, pattern in _RELATIONS:
        match = re.fullmatch(pattern, text)
        if match:
            subject = match[1].removesuffix('的').strip()
            if len(subject) >= 2 and not re.search(r'[,，、?]|以及|还是|不是|除了', subject):
                fields.update(subject + relation for relation in relations)
    return fields

def field_match(query, key):
    """Require the whole subject and attribute. BM25 alone only proposes candidates."""
    q, k = normalize(query), normalize(key)
    if contains(q, k):
        return 'exact'
    if len(k) < 3 or k.isascii():
        return None
    expanded, target = fold(q), fold(k)
    if contains(expanded, target):
        return 'phrase'
    spoken = _spoken(q)
    if spoken != q:
        if contains(fold(spoken), target):
            return 'phrase'
        # Generic project wording must still name the asset. Ledger.ask
        # checks all matching work streams for ambiguity before confirming.
        progress = re.fullmatch(r'(.{2,})(?:改造|施工|建设)进度', k)
        if progress and progress[1] + '工程进度' in spoken:
            return 'phrase'
    # Only allow small conversational insertions at a known attribute boundary.
    for suffix in _ATTRIBUTES:
        if not target.endswith(suffix):
            continue
        subject = target[:-len(suffix)]
        if len(subject) < 2:
            continue
        for left, right in ((subject, suffix), (suffix, subject)):
            start = expanded.find(left)
            if start < 0:
                continue
            start += len(left)
            end = expanded.find(right, start)
            if end >= start and end-start <= 8 and not _FILL.sub('', expanded[start:end]):
                return 'phrase'
    return None

def rank(query, documents, limit, *, field_matches=None):
    """Rank (text, optional field, metadata) triples. Only keep matching term counts."""
    q = normalize(query.strip())
    if not q or len(q) > 500:
        raise ValueError('INVALID_QUERY')
    wanted = set(terms(q)) | set(terms(_spoken(q)))
    intents = interpret(q)
    for field in intents:
        wanted.update(terms(field))
    for pattern, hints in _HINTS:
        if re.search(pattern, q):
            wanted.update(tokens(hints))
    df = Counter()
    matches = []
    count = size = 0
    for body, field, meta in documents:
        text = normalize(body)
        freq = Counter()
        length = 0
        for t in terms(text):
            length += 1
            if t in wanted:
                freq[t] += 1
        count += 1
        size += length
        direct = q in text
        match = None
        if field:
            match = field_matches.get(field) if field_matches is not None else field_match(q, field)
            if not match and normalize(field) in intents:
                match = 'semantic'
        if not (freq or direct or match):
            continue
        df.update(freq.keys())
        boost = (10 if direct else 0) + {'exact': 18, 'phrase': 13, 'semantic': 13, None: 0}[match]
        matches.append((freq, length, boost, meta))
    avg = max(size / max(count, 1), 1)
    idf = {t: math.log1p((count-n+0.5)/(n+0.5)) for t,n in df.items()}
    def scored():
        for freq, length, boost, meta in matches:
            norm = 1.2 * (0.25 + 0.75 * length / avg)
            score = sum(idf[t] * n * 2.2 / (n + norm) for t,n in freq.items())
            yield dict(meta, score=round(score+boost, 6))
    top = heapq.nsmallest(limit, scored(), key=lambda r: (-r['score'],r['path'],r.get('line',0)))
    return len(matches), top


# Offline benchmark, separate from project search.
TEST=[
('电池串口 修改波特率','串口通信 波特率 协议切换'),
('多窗口 抢单','并发领取 任务锁 协作 多窗口'),
('文件冲突 过期回收','文件预约 过期回收 会话锁'),
('恢复 历史快照','备份快照 历史恢复 数据核对'),
('本地模型 连接失败','向量模型 连接失败 关键词回退'),
('引用 来源版本','验收证据 引用 来源版本 核对'),
('ARM 编译器选择','工具链 ARM 交叉编译器'),
('产品页面 关键词研究','搜索优化 营销 关键词研究'),
('SQL 查询速度','数据库 SQL 查询索引优化'),
('固件 串口丢包','嵌入式 固件 串口丢包 排查'),
('多个窗口修改同一份资料','并发编辑资源占用 防止覆盖'),
('资料前后互相矛盾','冲突事实 过期版本和时间依据')]
NEG=['园艺浇花','古代诗歌赏析','拿铁咖啡的奶泡','天文观星指南']
def order(rows,rrf):
    if rrf:
        for col in ('lex','vec'):
            for i,r in enumerate(sorted(rows,key=lambda r:(-r[col],r['id'])),1):
                if r[col]>0:r['fusion']+=1/(60+i)
    return sorted(rows,key=lambda r:(-r['fusion' if rrf else 'score'],r['id']))
def main():
    import time, json, sys, statistics
    import experience as e
    import semantic as sem
    docs=[v for _,v in TEST]
    queries=[k for k,_ in TEST]+NEG
    vecs=[[0]*len(docs) for q in queries]
    if '--vector' in sys.argv:
        start=time.perf_counter()
        with sem.runner() as port:
            d=sem.embeddings(port,docs)
            qs=sem.embeddings(port,['Instruct: Retrieve applicable troubleshooting and project experience.\nQuery: '+q for q in queries])
            vecs=[[round(sum(x*y for x,y in zip(v,w)),5) for w in d] for v in qs]
        vector_ms=round((time.perf_counter()-start)*1000,2)
    else:vector_ms=None
    scores=[]
    for q,vs in zip(queries,vecs):
        accepted=[]
        for i,(text,v) in enumerate(zip(docs,vs)):
            eligible,ratio,hits=e.rank_terms(q,text,v)
            if eligible:accepted.append(dict(id=i,lex=ratio,vec=v,score=round(.55*ratio+.45*v,5),fusion=0))
        scores.append(accepted)
    report=dict(dataset='synthetic-holdout-12+4-v1',vector_ms=vector_ms,queries=len(TEST),negative=len(NEG),production='weighted')
    for mode in ('weighted','rrf'):
        times=[]
        for _ in range(100):
            begin=time.perf_counter_ns()
            predictions=[[r['id'] for r in order([dict(x) for x in pool],mode=='rrf')[:3]] for pool in scores]
            times.append((time.perf_counter_ns()-begin)/1000)
        report[mode]=dict(top3=sum(i in row for i,row in enumerate(predictions[:len(TEST)])),
                          false_hits=sum(bool(x) for x in predictions[len(TEST):]),median_sort_us=round(statistics.median(times),2),top3_ids=predictions)
    print(json.dumps(report,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
