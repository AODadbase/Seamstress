"""CI 的 ui-tests job：字体解析必须和本地测试容器一致（2026-12-28）。

tests/ui 里很多用例量文字宽度 / 是否被截断 / 折行，字体一换就红（PR 154 第一次跑：英文 / 西语小窗文字被截断，
因为 runner 上 sans-serif 落到 DejaVu Sans，本地是 Inter）。所以 CI 装同一套字体、放同一份 fontconfig
（tests/ui/ci/56-prefer-inter.conf，以及画法 tests/ui/ci/12-unhinted-grayscale.conf），再用本脚本按 fc-match 逐个核对（字体和画法）；对不上就失败，不让测试在别的字体上跑出假红 / 假绿。
EXPECT 是本地测试容器上 fc-match 的结果，字体栈（index.html 的 --sans / --display / --mono）变了要一起更新。
"""
import subprocess
import sys

EXPECT = {
    "sans-serif": "Inter", "system-ui": "Inter", "PingFang SC": "Inter", "Microsoft YaHei": "Inter",
    "Noto Sans SC": "Inter", "Noto Sans CJK SC": "Inter", "Hiragino Sans": "Inter", "Malgun Gothic": "Inter",
    "Cinzel": "Inter", "Times New Roman": "Liberation Serif", "serif": "DejaVu Serif",
    "monospace": "DejaVu Sans Mono", "Consolas": "DejaVu Sans Mono",
    ":lang=zh-cn": "WenQuanYi Zen Hei", ":lang=ja": "WenQuanYi Zen Hei", ":lang=ko": "WenQuanYi Zen Hei",
}

# 字形怎么画也要一致（PR 159 CI：runner 默认 RGB 次像素抗锯齿，白字边上出蓝 / 橙色边，墨白「截图里没有蓝」的用例读成蓝）：
# 本地容器是灰度抗锯齿、不 hinting、没有次像素（/etc/fonts/conf.d/12-unhinted-grayscale.conf，CI 放同一份 tests/ui/ci/12-unhinted-grayscale.conf）。
# fc-match 的格式：antialias rgba（5 = none）hintstyle（0 = hintnone）lcdfilter（0 = lcdnone）
RENDER = "%{antialias} %{rgba} %{hintstyle} %{lcdfilter}"
RENDER_WANT = "True 5 0 0"


def main():
    bad = []
    for pat, want in EXPECT.items():
        got = subprocess.run(["fc-match", "-f", "%{family[0]}", pat], capture_output=True, text=True).stdout.strip()
        rnd = subprocess.run(["fc-match", "-f", RENDER, pat], capture_output=True, text=True).stdout.strip()
        print(f"{pat:18} -> {got}  [{rnd}]")
        if got != want:
            bad.append(f"{pat}: 应为 {want}，实际 {got}")
        if rnd != RENDER_WANT:
            bad.append(f"{pat}: 抗锯齿 / 次像素 / hinting 应为 [{RENDER_WANT}]（antialias rgba hintstyle lcdfilter），实际 [{rnd}]")
    for b in bad:
        print("::error::[ui-font-parity] " + b)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
