import json, collections, statistics as S, sys
rows=[json.loads(l) for l in open(sys.argv[1])]
ok=[r for r in rows if "error" not in r and "p_n_u" in r]
M=1.2; FL=0.02
def wof(pn,pb):
    pn=min(max(pn,0.05),M); pb=min(max(pb,0.05),M)
    n,b=max(0,M-pn),max(0,M-pb); raw=0.5 if n+b<=0 else n/(n+b)
    return min(1-FL,max(FL,raw))
hb=lambda r,k="tl": r[k+"_boss"]*r["T_boss"]/r["boss_hp"]
hn=lambda r,k="tl": r[k+"_normal"]*r["T_norm"]/r["norm_hp"]
g=collections.defaultdict(list)
for r in ok: g[(r["cid"],r["comp"])].append(r)
def segments(vals, tol):
    """greedy plateau segmentation: new segment when the value leaves +-tol of the segment's first value"""
    segs=[]; cur=[vals[0]]
    for lv,v in vals[1:]:
        if abs(v/cur[0][1]-1)>tol: segs.append(cur); cur=[(lv,v)]
        else: cur.append((lv,v))
    segs.append(cur); return segs
print("class comp | e_n over levels 80..200: min median max | segments at 5%% / 10%% | e_b min med max | rho=e_n/e_b spread")
TOT={}
for key in sorted(g):
    rs=sorted(g[key],key=lambda r:r["level"])
    en=[(r["level"], r["p_n_u"]/hn(r)) for r in rs]; eb=[(r["level"], r["p_b_u"]/hb(r)) for r in rs]
    vn=[v for _,v in en]; vb=[v for _,v in eb]
    s5=segments(en,0.05); s10=segments(en,0.10)
    print("%-19s %-5s | n %.2f %.2f %.2f | segs %2d / %2d | b %.2f %.2f %.2f"%(key[0],"C" if key[1] else "-",min(vn),S.median(vn),max(vn),len(s5),len(s10),min(vb),S.median(vb),max(vb)))
# error of class-constant (median over levels) vs per-level truth, in w and in p_n
print()
for mode in ("class-constant e (median over levels)","step table (10% segments, mean e per segment)","step table (5% segments)"):
    errs=[];pn=[]
    for key,lst in g.items():
        rs=sorted(lst,key=lambda r:r["level"])
        en=[(r["level"], r["p_n_u"]/hn(r)) for r in rs]; eb=[(r["level"], r["p_b_u"]/hb(r)) for r in rs]
        if mode.startswith("class"):
            fn={lv:S.median(v for _,v in en) for lv,_ in en}; fb={lv:S.median(v for _,v in eb) for lv,_ in eb}
        else:
            tol=0.10 if "10%" in mode else 0.05
            fn={}; fb={}
            for seg in segments(en,tol):
                m=S.mean(v for _,v in seg)
                for lv,_ in seg: fn[lv]=m
            for seg in segments(eb,tol):
                m=S.mean(v for _,v in seg)
                for lv,_ in seg: fb[lv]=m
        for r in rs:
            p_n=fn[r["level"]]*hn(r); p_b=fb[r["level"]]*hb(r)
            errs.append(abs(wof(p_n,p_b)-r["w"])*100); pn.append(abs(p_n/r["p_n_u"]-1))
    errs.sort(); pn.sort()
    print("%-48s w err: mean %.1f p90 %.1f max %.1f within5 %.0f%% | p_n rel err median %.1f%% p90 %.1f%%"%(mode,S.mean(errs),errs[int(.9*len(errs))],errs[-1],100*sum(e<5 for e in errs)/len(errs),100*pn[len(pn)//2],100*pn[int(.9*len(pn))]))
