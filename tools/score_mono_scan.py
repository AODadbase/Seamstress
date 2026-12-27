"""全量单调扫描：每局每人，击杀 / 助攻 / 输出 / 控制 / 视野各 +10%（整数项至少 +1），看本人显示分最多掉多少。"""
import sys, copy, collections
import os; R = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, R); sys.path.insert(0, os.path.join(R, 'tools'))
import score_calib as C
from seamstress import score8 as S
FIELDS={"kills":"kills","assists":"assists","dmg":"totalDamageDealtToChampions","cc":"timeCCingOthers","vision":"visionScore"}
games=C.load_riot(sys.argv[1]); step=int(sys.argv[2]) if len(sys.argv)>2 else 1
def disp(g):
    gv=C.gv_of(g); res,_=C.indices(gv); return [t * S.DISP_K for t in res["totals"]], gv
worst=collections.defaultdict(lambda:(0.0,None)); cnt=collections.Counter(); n=0
for gi,g in enumerate(games[::step]):
    base,gv=disp(g)
    parts=g["_riot"][0]["info"]["participants"]
    for j in range(10):
        if gv.pvs[j].afk: continue
        for k,f in FIELDS.items():
            v=parts[j].get(f) or 0
            nv = v+max(1,round(v*0.1)) if k in ("kills","assists") else v*1.1+ (1 if v==0 and k!="dmg" else 0)
            g2={"_riot":(copy.deepcopy(g["_riot"][0]), g["_riot"][1])}
            g2["_riot"][0]["info"]["participants"][j][f]=nv
            # Riot 的 timeCCingOthers 是整数秒
            if k=="cc": g2["_riot"][0]["info"]["participants"][j][f]=int(round(nv))
            after,_=disp(g2)
            d=after[j]-base[j]; n+=1
            if d< -0.05: cnt[k]+=1
            if d< -0.13: cnt[k+">0.13"]+=1
            if d<worst[k][0]: worst[k]=(d,(gi*step,j,parts[j].get("championName")))
print("checks",n,"drops>0.05",dict(cnt)); print({k:(round(v[0],2),v[1]) for k,v in worst.items()})
