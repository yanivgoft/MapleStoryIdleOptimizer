import json, collections, statistics as S
hb=lambda r: r["tl_boss"]*r["T_boss"]/r["boss_hp"]
hn=lambda r: r["tl_normal"]*r["T_norm"]/r["norm_hp"]
rs=[json.loads(l) for l in open("/tmp/estimate_curve.jsonl")]
print("errors", sum("error" in r for r in rs)); rs=[r for r in rs if "error" not in r]
g=collections.defaultdict(dict)
for r in rs:
    ch,st=[int(x) for x in r["stage_s"].split("-")]
    g[(r["cid"],r["comp"])][(ch,st)]=(r["p_n_u"]/hn(r), r["p_b_u"]/hb(r), r["T_norm"], r["T_boss"])
def runs(seq, tol):
    """number of segments in stage order when value leaves +-tol of segment start"""
    segs=[]; cur=[seq[0]]
    for k,v in seq[1:]:
        if abs(v/cur[0][1]-1)>tol: segs.append(cur); cur=[(k,v)]
        else: cur.append((k,v))
    segs.append(cur); return segs
print("class comp | e_n over all stages: min median max | stage-order segments at 5%% / 10%% | e_b min med max | distinct (T_n,T_b)")
for key in sorted(g):
    d=g[key]; ks=sorted(d)
    en=[(k,d[k][0]) for k in ks]; eb=[(k,d[k][1]) for k in ks]
    vn=[v for _,v in en]; vb=[v for _,v in eb]
    print("%-12s %-5s | n %.2f %.2f %.2f | %3d / %3d | b %.2f %.2f %.2f | %s"%(key[0],"C" if key[1] else "-",min(vn),S.median(vn),max(vn),len(runs(en,0.05)),len(runs(en,0.10)),min(vb),S.median(vb),max(vb), sorted({(d[k][2],d[k][3]) for k in ks})))
# by chapter: median e_n per chapter for fp_mage nocomp / hero etc: print compact for a few chapters
for key in (("fp_mage",False),("fp_mage",True),("bowmaster",False),("hero",False),("night_lord",True)):
    d=g[key]; line=[]
    for ch in (20,24,28,29,32,35,38,39,42,45,50):
        v=[d[k][0] for k in d if k[0]==ch]
        line.append("%d:%.2f(%.2f-%.2f)"%(ch,S.median(v),min(v),max(v)))
    print(key, " ".join(line))
# stage-to-stage jumpiness: within a chapter, spread of e_n across the stages
spread=[]
for key,d in g.items():
    for ch in range(20,51):
        v=[d[k][0] for k in d if k[0]==ch]
        if len(v)>1: spread.append((max(v)-min(v))/S.median(v))
print("within-chapter spread of e_n (max-min)/median: median %.2f p90 %.2f max %.2f"%(S.median(spread),sorted(spread)[int(.9*len(spread))],max(spread)))
# error of using a per-(class,comp) value constant over stages >=39 and per-chapter value
import math
M=1.2
def wof(pn,pb):
    pn=min(max(pn,0.05),M); pb=min(max(pb,0.05),M)
    n,b=max(0,M-pn),max(0,M-pb); raw=0.5 if n+b<=0 else n/(n+b)
    return min(0.98,max(0.02,raw))
rows_by=collections.defaultdict(dict)
for r in rs: rows_by[(r["cid"],r["comp"])][tuple(int(x) for x in r["stage_s"].split("-"))]=r
for name,fn in (("class constant over all 418 stages (median)",lambda d,ks:{k:S.median(d[x][0] for x in d) for k in ks}),
                ("per chapter median (31 chapters)",None)):
    errs=[]; errp=[]
    for key,rowsd in rows_by.items():
        d=g[key]
        for k,r in rowsd.items():
            if name.startswith("class"):
                en=S.median(v[0] for v in d.values()); eb=S.median(v[1] for v in d.values())
            else:
                en=S.median(d[x][0] for x in d if x[0]==k[0]); eb=S.median(d[x][1] for x in d if x[0]==k[0])
            pn=en*hn(r); pb=eb*hb(r)
            errs.append(abs(wof(pn,pb)-r["w"])*100); errp.append(abs(pn/r["p_n_u"]-1))
    errs.sort(); errp.sort()
    print("%-45s w err mean %.1f p90 %.1f max %.1f within5 %.0f%% | p_n relerr median %.1f%% p90 %.1f%%"%(name,S.mean(errs),errs[int(.9*len(errs))],errs[-1],100*sum(e<5 for e in errs)/len(errs),100*errp[len(errp)//2],100*errp[int(.9*len(errp))]))
