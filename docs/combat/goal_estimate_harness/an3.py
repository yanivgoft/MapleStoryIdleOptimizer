import json, collections, statistics as S, sys, math
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
rows=[json.loads(l) for l in open(sys.argv[1])]
ok=[r for r in rows if "error" not in r and "p_n" in r]
M=1.2; FL=0.02
def wof(pn,pb):
    pn=min(max(pn,0.05),M); pb=min(max(pb,0.05),M)   # reading bounds
    n,b=max(0,M-pn),max(0,M-pb)
    raw=0.5 if n+b<=0 else n/(n+b)
    return min(1-FL,max(FL,raw))
def hb(r,k): return r[k+"_boss"]*r["T_boss"]/r["boss_hp"]
def hn(r,k): return r[k+"_normal"]*r["T_norm"]/r["norm_hp"]
def unclipped(p): return 0.06<p<1.15
def med(v): return S.median(v) if v else None
def spearman(a,b):
    def rk(x):
        o=sorted(range(len(x)),key=lambda i:x[i]); r=[0]*len(x); i=0
        while i<len(o):
            j=i
            while j+1<len(o) and x[o[j+1]]==x[o[i]]: j+=1
            for k in range(i,j+1): r[o[k]]=(i+j)/2
            i=j+1
        return r
    ra,rb=rk(a),rk(b); ma,mb=S.mean(ra),S.mean(rb)
    num=sum((x-ma)*(y-mb) for x,y in zip(ra,rb)); den=math.sqrt(sum((x-ma)**2 for x in ra)*sum((y-mb)**2 for y in rb))
    return num/den if den else float("nan")
def calib(kind, scheme):
    """returns function(r)->(e_n,e_b) under the scheme"""
    base=[r for r in ok if r["var"]=="base"]
    def collect(sel):
        en=[r["p_n"]/hn(r,kind) for r in sel if unclipped(r["p_n"])]
        eb=[r["p_b"]/hb(r,kind) for r in sel if unclipped(r["p_b"])]
        return med(en), med(eb)
    cache={}
    def f(r):
        if scheme=="none": return 1.0,1.0
        if scheme=="comp":   # per comp only (global median), leave stage out is irrelevant (class-free)
            key=("comp",r["comp"])
            if key not in cache: cache[key]=collect([x for x in base if x["comp"]==r["comp"]])
            return cache[key]
        if scheme=="class_loso":
            key=("cl",r["cid"],r["comp"],r["stage_s"])
            if key not in cache: cache[key]=collect([x for x in base if x["cid"]==r["cid"] and x["comp"]==r["comp"] and x["stage_s"]!=r["stage_s"]])
            return cache[key]
        if scheme=="class_all":
            key=("ca",r["cid"],r["comp"])
            if key not in cache: cache[key]=collect([x for x in base if x["cid"]==r["cid"] and x["comp"]==r["comp"]])
            return cache[key]
        if scheme=="stage_insample":
            key=("si",r["cid"],r["comp"],r["stage_s"])
            if key not in cache: cache[key]=collect([x for x in base if x["cid"]==r["cid"] and x["comp"]==r["comp"] and x["stage_s"]==r["stage_s"]])
            return cache[key]
    return f
def evaluate(kind, scheme, subset=lambda r:True):
    f=calib(kind,scheme)
    errs=[];perr_n=[];perr_b=[];wt=[];wh=[]; cls_ok=0; n=0; interior=[]
    for r in ok:
        if not subset(r): continue
        en,eb=f(r)
        if en is None or eb is None: continue
        pn=min(max(en*hn(r,kind),0.05),M); pb=min(max(eb*hb(r,kind),0.05),M)
        w=wof(pn,pb); errs.append(abs(w-r["w"])*100); wt.append(r["w"]); wh.append(w)
        n+=1
        if unclipped(r["p_n"]): perr_n.append(abs(pn/r["p_n"]-1))
        if unclipped(r["p_b"]): perr_b.append(abs(pb/r["p_b"]-1))
        if r["p_n"]<1.2 and r["p_b"]<1.2: interior.append(abs(w-r["w"])*100)
    pct=lambda v,q: sorted(v)[min(len(v)-1,int(q*len(v)))]
    return dict(n=n, w_mean=S.mean(errs), w_max=max(errs), w_p90=pct(errs,.9), within5=sum(e<5 for e in errs)/len(errs), rho=spearman(wt,wh),
                pn_med=S.median(perr_n), pn_p90=pct(perr_n,.9), pb_med=S.median(perr_b), pb_p90=pct(perr_b,.9),
                int_n=len(interior), int_mean=S.mean(interior) if interior else None, int_max=max(interior) if interior else None, int_within5=(sum(e<5 for e in interior)/len(interior)) if interior else None)
if __name__=="__main__":
    for kind in ("tl","avg"):
        for scheme in ("none","comp","class_loso","class_all","stage_insample"):
            e=evaluate(kind,scheme)
            print("%-4s %-15s n=%d  w: mean %.1f p90 %.1f max %.1f pts, within5 %.0f%%, rank corr %.3f | p_n relerr med %.0f%% p90 %.0f%% ; p_b med %.0f%% p90 %.0f%% | interior(n=%d) w mean %.1f max %.1f within5 %.0f%%"%(
                kind,scheme,e["n"],e["w_mean"],e["w_p90"],e["w_max"],100*e["within5"],e["rho"],100*e["pn_med"],100*e["pn_p90"],100*e["pb_med"],100*e["pb_p90"],e["int_n"],e["int_mean"],e["int_max"],100*e["int_within5"]))
