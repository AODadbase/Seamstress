"""金样本：按当前代码重算 tests/fixtures/score_v4_golden.json 的 v4（打印变化）。"""
import sys, gzip, json
import os; R = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, R); sys.path.insert(0, os.path.join(R, 'tools'))
import riot_calib_fetch as F
from cloudbot import adapter
from seamstress import score8 as S
fx=os.path.join(R, 'tests', 'fixtures') + os.sep
games=[F.restore(json.loads(l)) for l in gzip.open(fx+'score_v4_golden.jsonl.gz','rt',encoding='utf-8')]
want=json.load(open(fx+'score_v4_golden.json',encoding='utf-8')); reps={}
for w in want:
    if w["game"] not in reps:
        m,tl=games[w["game"]]; rep=adapter.build_report(m,tl,[]); S.rate(rep,rep.match,rep.timeline); reps[w["game"]]=rep
    got=round(S.disp(reps[w["game"]].players[w["idx"]].total),2)
    if got!=w["v4"]: print(w["champion"],w["kda"],w["v4"],"->",got)
    w["v4"]=got
json.dump(want,open(fx+'score_v4_golden.json','w'),ensure_ascii=False,indent=1)
