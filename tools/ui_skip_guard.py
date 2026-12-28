"""CI 防呆：tests/ui 不许再静默跳过（2026-12-28，PM 要求）。

起因：tests.yml 的主测试步骤不装 Playwright，tests/ui 下 45 个文件开头 importorskip("playwright") 整个跳过，
新加的 UI 测试在 CI 上一条都没跑、passed 数不变，也没人发现。

用法（ui-tests job 的最后一步）：
    python tools/ui_skip_guard.py par.xml timing.xml

读 pytest 的 junit XML，按文件统计：一个文件里收集到的用例全部 skip，就算「整个文件被跳过」。
- 整个文件被跳过的，只允许是下面 ALLOWED 里列出的（各写明原因）；多出一个就失败；
- 任何 skip 原因里提到 playwright / chromium 的，直接失败（说明浏览器没装上）；
- 被 skip 的用例总数超过 MAX_SKIPPED 就失败（防止某个开关把一大片用例悄悄关掉）；
- tests/ui 下每个 test_*.py 都必须在 junit 里出现（没被收集也算静默跳过）；
- 一条用例都没收集到也失败。
不看产品代码，只看 XML；本地也能跑：pytest tests/ui --junitxml=x.xml 之后 python tools/ui_skip_guard.py x.xml。
"""
import collections
import glob
import os
import sys
import xml.etree.ElementTree as ET

# 允许整个文件跳过的：{模块名: 原因}。新增要写原因，PR 里交 PM 审。
ALLOWED = {
}
# 被 skip 的用例总数上限。2026-12-28 本地 Linux 全量：1785 条，跳过 0 条；留一点余量给以后按平台跳过的个别用例
MAX_SKIPPED = 10
BAD_REASON = ("playwright", "chromium", "browsertype.launch", "executable doesn't exist")


def main(paths):
    per_file = collections.defaultdict(lambda: [0, 0])     # 模块 -> [收集到的, 跳过的]
    skipped, bad = 0, []
    for path in paths:
        try:
            root = ET.parse(path).getroot()
        except (OSError, ET.ParseError) as e:
            print(f"::error::[ui-skip-guard] 读不到 {path}：{e}（测试步骤没跑起来？）")
            return 1
        for case in root.iter("testcase"):
            # 普通用例 classname = tests.ui.test_x（或 .Class）；整个模块在收集阶段被跳过时 classname 为空、name = tests.ui.test_x
            mod = (case.get("classname") or case.get("name") or "?").split(".")
            mod = next((m for m in mod if m.startswith("test_")), ".".join(mod))
            per_file[mod][0] += 1
            sk = case.find("skipped")
            if sk is not None:
                per_file[mod][1] += 1
                skipped += 1
                why = ((sk.get("message") or "") + " " + (sk.text or "")).lower()
                if any(w in why for w in BAD_REASON):
                    bad.append(f"{mod}::{case.get('name')}：{why.strip()[:160]}")
    total = sum(n for n, _ in per_file.values())
    whole = sorted(m for m, (n, s) in per_file.items() if n and n == s)
    extra = [m for m in whole if m not in ALLOWED]
    ui = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests", "ui")
    on_disk = sorted(os.path.basename(f)[:-3] for f in glob.glob(os.path.join(ui, "test_*.py")))
    missing = [m for m in on_disk if m not in per_file and m not in ALLOWED]
    print(f"[ui-skip-guard] 文件 {len(per_file)} 个，用例 {total} 条，跳过 {skipped} 条（上限 {MAX_SKIPPED}），整个文件被跳过 {len(whole)} 个")
    fail = []
    if not total:
        fail.append("一条用例都没收集到")
    if bad:
        fail.append("有用例因为浏览器没装上被跳过：\n  " + "\n  ".join(bad[:20]))
    if extra:
        fail.append("这些文件整个被跳过（不在允许名单里）：" + ", ".join(extra))
    if missing:
        fail.append("这些测试文件在 junit 里一条都没有（没被收集？）：" + ", ".join(missing))
    if skipped > MAX_SKIPPED:
        fail.append(f"跳过的用例 {skipped} 条，超过上限 {MAX_SKIPPED}")
    for f in fail:
        print("::error::[ui-skip-guard] " + f.replace("\n", "%0A"))
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
