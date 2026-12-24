import json, collections, statistics as S, sys
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
rows=[json.loads(l) for l in open("/tmp/estimate_pert_late.jsonl")]
ok=[r for r in rows if "error" not in r and "p_n_u" in r]
M=1.2; FL=0.02
def wof(pn,pb):
    pn=min(max(pn,0.05),M); pb=min(max(pb,0.05),M)
    n,b=max(0,M-pn),max(0,M-pb); raw=0.5 if n+b<=0 else n/(n+b)
    return min(1-FL,max(FL,raw))
hb=lambda r,k="tl": r[k+"_boss"]*r["T_boss"]/r["boss_hp"]
hn=lambda r,k="tl": r[k+"_normal"]*r["T_norm"]/r["norm_hp"]
g=collections.defaultdict(dict)
for r in ok: g[(r["cid"],r["comp"],r["stage_s"])][r["pert"]]=r
groups={"+10 % multiplicative (damage, boss, normal, crit, status, def_pen, final, skill_lvl_all+10)":["damage+10","boss_damage+10","normal_damage+10","crit_damage+10","status_effect_damage+10","def_pen+10","final_damage x1.1","skill_lvl_all+10"],
"+50 % multiplicative (same stats)":["damage+50","boss_damage+50","normal_damage+50","crit_damage+50","status_effect_damage+50","def_pen+50","final_damage x1.5","skill_lvl_all+30"],
"row-mix / rotation stats (skill_damage, attack speed, cooldown, targets, buff duration)":["skill_damage+10","skill_damage+50","attack_speed+10","attack_speed+30","cdr+3","cdr+8","targets+1","targets+3","buff_dur+10","buff_dur+30"],
"level +-10":["level-10","level+10"]}
def stats(v): 
    v=sorted(v); return "mean %4.1f  p50 %4.1f  p90 %4.1f  max %4.1f  within5 %3.0f%%  within2 %3.0f%%"%(S.mean(v),v[len(v)//2],v[int(.9*len(v))],v[-1],100*sum(x<5 for x in v)/len(v),100*sum(x<2 for x in v)/len(v))
for title,names in groups.items():
    fr=[];bt=[];ba=[]
    for key,d in g.items():
        base=d.get("base")
        if not base or not (0.05<base["p_n"]<1.2 and 0.05<base["p_b"]<1.2): continue
        en=base["p_n_u"]/hn(base); eb=base["p_b_u"]/hb(base)
        en2=base["p_n_u"]/hn(base,"avg"); eb2=base["p_b_u"]/hb(base,"avg")
        for nm in names:
            r=d.get(nm)
            if not r: continue
            fr.append(abs(r["w"]-base["w"])*100)
            bt.append(abs(r["w"]-wof(en*hn(r),eb*hb(r)))*100)
            ba.append(abs(r["w"]-wof(en2*hn(r,"avg"),eb2*hb(r,"avg")))*100)
    print(title, "(n=%d)"%len(fr))
    print("   frozen (old w)          :", stats(fr))
    print("   calibrate+rescale (tl)  :", stats(bt))
    print("   calibrate+rescale (avg) :", stats(ba))
# distribution of w across base groups
ws=[d["base"]["w"] for d in g.values() if "base" in d]
print("base w distribution: min %.2f p10 %.2f median %.2f p90 %.2f max %.2f"%(min(ws),sorted(ws)[len(ws)//10],S.median(ws),sorted(ws)[9*len(ws)//10],max(ws)))
print("base p_n/p_b: median p_n %.2f p_b %.2f"%(S.median(d["base"]["p_n"] for d in g.values() if "base" in d),S.median(d["base"]["p_b"] for d in g.values() if "base" in d)))
