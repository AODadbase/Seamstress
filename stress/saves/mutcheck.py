"""变异检查：在 /tmp 下的**拷贝**里故意改坏产品代码，证明本目录的脚本会变红（产品仓库一个字节不动）。
  M1 nobak     coins.py 读不懂 coins.json 时不再改名成 .bad-<时间>   → fuzz_240（只坏 coins.json，300 份）必须报 OVERWRITE_NOBAK
  M2 kxlost    ach_expand3._legacy_patch 不再迁移 2.3.x 的季 key      → upgrade_240（重度号）必须报「海克斯计数迁移后不等」
  M3 tornwrite coins._save 直接覆盖写 coins.json（不走临时文件 + 替换） → failwrite_240 必须报「coins.json 被写坏了」
另跑一次 M1 的对照（未改的 main，同样 300 份）：必须没有 coins.json 的 OVERWRITE_NOBAK。
    python -I stress/saves/mutcheck.py
"""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get("STRESS_SRC", "/home/user/seamstress")
TMP = os.environ.get("STRESS_TMP", "/tmp/stress-saves")
M = os.path.join(TMP, "mutants")

MUTS = {
    "nobak": ("seamstress/coins.py",
              '                os.replace(self.path, self.path + f".bad-{int(time.time())}")',
              "                pass  # MUTANT: 不备份坏文件"),
    "kxlost": ("seamstress/ach_expand3.py",
               "    if sk in LEGACY_KEYS:\n        return LEGACY_KEYS[sk]",
               '    if sk in LEGACY_KEYS:\n        return ""  # MUTANT: 旧季 key 不迁移'),
    "tornwrite": ("seamstress/coins.py",
                  '        tmp = self.path + ".tmp"\n        try:\n            with open(tmp, "w", encoding="utf-8") as f:\n'
                  '                json.dump(self.data, f, ensure_ascii=False, separators=(",", ":"))\n'
                  '                f.flush()\n                os.fsync(f.fileno())\n            os.replace(tmp, self.path)',
                  '        try:  # MUTANT: 直接覆盖写原文件\n            with open(self.path, "w", encoding="utf-8") as f:\n'
                  '                json.dump(self.data, f, ensure_ascii=False, separators=(",", ":"))\n'
                  '                f.flush()\n                os.fsync(f.fileno())'),
}


def make(name):
    d = os.path.join(M, name)
    shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(os.path.join(SRC, "seamstress"), os.path.join(d, "seamstress"),
                    ignore=shutil.ignore_patterns("__pycache__"))
    os.makedirs(os.path.join(d, "tests"))
    shutil.copy(os.path.join(SRC, "config.toml"), d)
    shutil.copy(os.path.join(SRC, "tests", "hof_fixtures.py"), os.path.join(d, "tests"))
    rel, old, new = MUTS[name]
    p = os.path.join(d, rel)
    s = open(p, encoding="utf-8").read()
    assert s.count(old) == 1, f"{name}: 变异点找不到（产品代码改过？）"
    open(p, "w", encoding="utf-8").write(s.replace(old, new))
    return d


def run(script, src, extra_env, args=()):
    env = {**os.environ, "STRESS_SRC": src, **extra_env}
    r = subprocess.run([sys.executable, "-I", os.path.join(HERE, script), *args], capture_output=True, text=True, env=env,
                       timeout=3600)
    return r.returncode, r.stdout + r.stderr


def main():
    ok = True
    rc, out = run("fuzz_240.py", make("nobak"), {"STRESS_FUZZ_OUT": os.path.join(TMP, "mut-fuzz")},
                  ["--n", "300", "--workers", "1", "--targets", "coins.json"])
    red = "OVERWRITE_NOBAK" in out and "coins.json:overwrite" in out
    print(f"M1 nobak     → {'变红 ✔' if red else '没变红 ✘'}")
    print("   " + next((ln for ln in out.splitlines() if "coins.json:overwrite" in ln), "(无)").strip())
    ok &= red
    rc, out = run("fuzz_240.py", SRC, {"STRESS_FUZZ_OUT": os.path.join(TMP, "mut-fuzz-ctl")},
                  ["--n", "300", "--workers", "1", "--targets", "coins.json"])
    clean = "coins.json:overwrite" not in out
    print(f"M1 对照(main) → {'无 coins 覆盖 ✔' if clean else '对照也红 ✘'}")
    ok &= clean
    rc, out = run("upgrade_240.py", make("kxlost"), {"STRESS_UPGRADE_WORK": os.path.join(TMP, "mut-upg")}, ["--profiles", "heavy"])
    red = rc != 0 and "海克斯计数迁移后不等" in out
    print(f"M2 kxlost    → {'变红 ✔' if red else '没变红 ✘'}")
    print("   " + next((ln for ln in out.splitlines() if "海克斯计数迁移后不等" in ln), "(无)").strip())
    ok &= red
    rc, out = run("failwrite_240.py", make("tornwrite"), {"STRESS_FAILWRITE_WORK": os.path.join(TMP, "mut-fw")})
    red = rc != 0 and "coins.json 被写坏了" in out
    print(f"M3 tornwrite → {'变红 ✔' if red else '没变红 ✘'}")
    print("   " + next((ln for ln in out.splitlines() if "coins.json 被写坏了" in ln), "(无)").strip())
    ok &= red
    print("[mutcheck]", "全部按预期变红" if ok else "有变异没被抓到")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
