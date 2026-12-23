"""Frozen synthetic holdout. Compare on exactly the same candidate set, without changing production ranking."""
import time,json,sys,statistics,math
import experience as e
import semantic as sem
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
