"""重新生成 seamstress/fame_preview_data.py：称号详情页「试穿 · 赛后战报」用的固定对局（假名字）。

用测试里的模拟器出一局峡谷胜利（种子 3，和 tests/test_report_skin.py 同一局），取整卡要的 rows / head / curve，
去掉称号（fame）后按语言存成 Python 字面量（随包发布，不用改打包清单）。改了模拟器或 charts 的行格式时重跑：
    python tools/gen_fame_preview.py
"""
import os
import pprint
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]

from seamstress import charts, postgame as P  # noqa: E402
from tests import r210_sim as SIM  # noqa: E402


def build() -> dict:
    """生成内容（tests/test_fame_preview.py 用它核对仓库里的 fame_preview_data.py 没过期）。"""
    g = SIM.simulate(seed=3, v5=True, win100=True)
    rep = P.parse(g["eog"])
    P.attach_match(rep, {"match": g["match"], "timeline": g["timeline"], "rank": None})
    P.assign_titles(rep)
    curve = P.curve_of(rep)
    out = {}
    for lang in ("zh", "en"):
        rows = charts.rank_rows_from_report(rep, "mine", lang)
        for r in rows:
            r.pop("fame", None)
            r["me"] = False
        out[lang] = {"rows": rows, "head": charts.head_from_report(rep, lang)}
    out["curve"] = curve
    return out


def main() -> None:
    out = build()
    path = os.path.join(ROOT, "seamstress", "fame_preview_data.py")
    with open(path, "w", encoding="utf-8") as f:
        f.write('"""称号详情页战报预览的固定对局（tools/gen_fame_preview.py 生成，不要手改）。"""\n')
        f.write("# flake8: noqa\n")
        f.write("DATA = " + pprint.pformat(out, width=160, sort_dicts=True) + "\n")
    print(path, os.path.getsize(path))


if __name__ == "__main__":
    main()
