"""升级迁移中途写失败：2.3.3 真存档第一次用 2.4.0 启动（含读到海克斯表后补发）时，在第 k 个写盘动作上注入故障，
k 取遍这次启动里的每一个写盘动作（open 写 / 第一次 write / fsync / mkstemp / fdopen / os.replace / shutil.copy*），三种故障：
  once      这一个动作抛 OSError(EIO)，之后恢复
  partial   这一次 write 只写进一半就抛 OSError(ENOSPC)（磁盘写到一半满了）；非 write 动作同 once
  full      从这一个动作起全部抛 OSError(ENOSPC)（磁盘满了一直没腾出来）
断言：
  1. 每个数据文件要么和原件字节相同，要么是一份完整、读得出来、好数据不少的新文件（不允许截断 / 空 / 半个 JSON）
  2. 启动不抛未捕获异常（抛了 = 真 App 起不来，记为 CRASH，单列）
  3. 恢复磁盘后正常再启动：成就 / 称号 / 对局数不少；SS币和无故障升级的结果比：不许多发（重复发币），少发单列
    python -I stress/saves/failwrite_240.py
"""
from __future__ import annotations

import builtins
import errno
import json
import os
import shutil
import sys
import tempfile
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _boot as B  # noqa: E402

WORK = os.environ.get("STRESS_FAILWRITE_WORK", os.path.join(B.TMP, "failwrite"))
DATA = ("hall_of_fame.json", "coins.json", "settings.json", "friends.json")


class Faults:
    def __init__(self, root):
        self.root = os.path.abspath(root)
        self.ops: list = []
        self.k = -1
        self.mode = "count"
        self.dead = False

    def ours(self, p):
        try:
            return os.path.abspath(os.fspath(p)).startswith(self.root + os.sep)
        except TypeError:
            return False

    def hit(self, op, path, partial_ok=False):
        """登记一个写盘动作；到了第 k 个就按模式抛错。返回 'partial' 时由调用方写一半再抛。"""
        i = len(self.ops)
        self.ops.append((op, os.path.basename(str(path))))
        if self.mode == "count":
            return None
        if self.dead or i == self.k:
            if self.mode == "full":
                self.dead = True
            if self.mode == "partial" and partial_ok and i == self.k:
                return "partial"
            raise OSError(errno.ENOSPC if self.mode != "once" else errno.EIO, f"injected {self.mode} at op {i} {op}")
        return None


class WFile:
    """包一层写文件对象：第一次 write 算一个动作（partial 模式写一半再抛）。"""

    def __init__(self, f, fl: Faults, path):
        self._f, self._fl, self._p, self._first = f, fl, path, True

    def write(self, s):
        if self._first:
            self._first = False
            r = self._fl.hit("write", self._p, partial_ok=True)
            if r == "partial":
                self._f.write(s[: max(1, len(s) // 2)])
                self._f.flush()
                raise OSError(errno.ENOSPC, "injected partial write (disk full)")
        elif self._fl.dead:
            raise OSError(errno.ENOSPC, "injected (disk still full)")
        return self._f.write(s)

    def __getattr__(self, k):
        return getattr(self._f, k)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return self._f.__exit__(*a)

    def __iter__(self):
        return iter(self._f)


def install(fl: Faults):
    real = {"open": builtins.open, "replace": os.replace, "rename": os.rename, "fsync": os.fsync,
            "mkstemp": tempfile.mkstemp, "fdopen": os.fdopen, "copyfile": shutil.copyfile, "copy2": shutil.copy2}

    def fopen(file, mode="r", *a, **kw):
        if isinstance(file, (str, bytes, os.PathLike)) and any(c in mode for c in "wax+") and fl.ours(file):
            fl.hit("open", file)
            return WFile(real["open"](file, mode, *a, **kw), fl, file)
        return real["open"](file, mode, *a, **kw)

    def freplace(src, dst, *a, **kw):
        if fl.ours(dst):
            fl.hit("replace", dst)
        return real["replace"](src, dst, *a, **kw)

    def frename(src, dst, *a, **kw):
        if fl.ours(dst):
            fl.hit("rename", dst)
        return real["rename"](src, dst, *a, **kw)

    def ffsync(fd):
        fl.hit("fsync", f"fd{fd}") if fl.mode != "count" or True else None
        return real["fsync"](fd)

    def fmkstemp(*a, **kw):
        d = kw.get("dir")
        if d and fl.ours(os.path.join(d, "x")):
            fl.hit("mkstemp", kw.get("prefix", "?"))
        return real["mkstemp"](*a, **kw)

    def ffdopen(fd, mode="r", *a, **kw):
        f = real["fdopen"](fd, mode, *a, **kw)
        if any(c in mode for c in "wax+"):
            fl.hit("fdopen", f"fd{fd}")
            return WFile(f, fl, f"fd{fd}")
        return f

    def fcopyfile(src, dst, *a, **kw):
        if fl.ours(dst):
            fl.hit("copy", dst)
        return real["copyfile"](src, dst, *a, **kw)

    def fcopy2(src, dst, *a, **kw):
        if fl.ours(dst):
            fl.hit("copy2", dst)
        return real["copy2"](src, dst, *a, **kw)

    builtins.open, os.replace, os.rename, os.fsync = fopen, freplace, frename, ffsync
    tempfile.mkstemp, os.fdopen, shutil.copyfile, shutil.copy2 = fmkstemp, ffdopen, fcopyfile, fcopy2

    def undo():
        builtins.open, os.replace, os.rename, os.fsync = real["open"], real["replace"], real["rename"], real["fsync"]
        tempfile.mkstemp, os.fdopen, shutil.copyfile, shutil.copy2 = real["mkstemp"], real["fdopen"], real["copyfile"], real["copy2"]
    return undo


def facts(d):
    f = B.facts_from_dir(d)
    return f


def fresh(profile, name):
    d = os.path.join(WORK, name)
    shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(os.path.join(B.GOLDEN, profile), d)
    return d


def one(profile, clock, k, mode):
    d = fresh(profile, f"{profile}-case")
    orig = B.snapshot(d)
    fl = Faults(d)
    fl.k, fl.mode = k, mode
    undo = install(fl)
    crash = None
    try:
        B.boot(d, B.Clock(clock), with_table=B.aug_rows(B.AUG_IDS))
    except Exception as e:                              # noqa: BLE001
        tb = traceback.extract_tb(e.__traceback__)
        prod = [x for x in tb if "/seamstress/" in x.filename and "/stress/" not in x.filename]
        fr = prod[-1] if prod else tb[-1]
        crash = f"{type(e).__name__}@{os.path.basename(fr.filename)}:{fr.lineno}:{fr.name}: {e}"
    finally:
        undo()
    probs = []
    now = B.snapshot(d)
    for n in DATA:
        if n not in orig and n not in now:
            continue
        if now.get(n) == orig.get(n):
            continue
        try:
            o = json.loads(now[n].decode("utf-8"))
            assert isinstance(o, dict)
        except Exception as e:                          # noqa: BLE001
            probs.append(f"{n} 被写坏了（{type(e).__name__}，{len(now.get(n, b''))}B，原件 {len(orig.get(n, b''))}B）")
    tmps = [n for n in now if n.endswith(".tmp") and n not in orig]
    of, nf = facts_of(orig, d + "-o"), B.facts_from_dir(d)
    for key in ("ach", "owned", "hidden", "party"):
        if key in of and key in nf and not set(of[key]) <= set(nf[key]):
            probs.append(f"故障那次启动后 {key} 少了 {len(set(of[key]) - set(nf[key]))} 个")
    if "games" in of and nf.get("games") != of["games"]:
        probs.append(f"故障那次启动后对局数 {of['games']} → {nf.get('games')}")
    # 恢复：磁盘好了，正常再起一次
    rec_crash = None
    try:
        B.boot(d, B.Clock(clock + 30), with_table=B.aug_rows(B.AUG_IDS))
    except Exception as e:                              # noqa: BLE001
        rec_crash = f"{type(e).__name__}: {e}"
    rf = B.facts_from_dir(d)
    return {"k": k, "mode": mode, "op": fl.ops[k] if k < len(fl.ops) else None, "crash": crash, "probs": probs,
            "tmps": tmps, "rec_crash": rec_crash, "final": {"ach": len(rf.get("ach", [])), "balance": rf.get("balance"),
                                                             "owned": len(rf.get("owned", [])), "games": rf.get("games")},
            "final_ach": rf.get("ach"), "final_log": [(e.get("kind"), e.get("amount")) for e in rf.get("log", [])]}


def facts_of(snap, tmpdir):
    shutil.rmtree(tmpdir, ignore_errors=True)
    os.makedirs(tmpdir)
    for n, b in snap.items():
        with open(os.path.join(tmpdir, n), "wb") as f:
            f.write(b)
    return B.facts_from_dir(tmpdir)


def main():
    import logging
    logging.disable(logging.CRITICAL)
    t0 = time.time()
    os.makedirs(WORK, exist_ok=True)
    fails, crashes, notes = [], {}, []
    total = 0
    for profile in ("new", "mid", "heavy"):
        man = json.load(open(os.path.join(B.GOLDEN, f"{profile}.manifest.json")))
        clock = man["clock"] + 3600 * 5
        # 无故障参照：同一份存档、同一时钟、同样的两次启动
        d = fresh(profile, f"{profile}-ref")
        fl = Faults(d)
        undo = install(fl)
        try:
            B.boot(d, B.Clock(clock), with_table=B.aug_rows(B.AUG_IDS))
        finally:
            undo()
        B.boot(d, B.Clock(clock + 30), with_table=B.aug_rows(B.AUG_IDS))
        ref = B.facts_from_dir(d)
        n_ops = len(fl.ops)
        print(f"== {profile}: 升级启动一共 {n_ops} 个写盘动作：{fl.ops}", flush=True)
        for mode in ("once", "partial", "full"):
            for k in range(n_ops):
                total += 1
                r = one(profile, clock, k, mode)
                tag = f"{profile}/{mode}/k={k} {r['op']}"
                if r["crash"]:
                    crashes.setdefault(r["crash"].split(":")[0] + ":" + r["crash"].split(":")[1], []).append(tag)
                for p in r["probs"]:
                    fails.append(f"{tag}: {p}")
                if r["rec_crash"]:
                    fails.append(f"{tag}: 恢复后正常启动也崩：{r['rec_crash']}")
                if r["final_ach"] is not None and not set(ref["ach"]) <= set(r["final_ach"]):
                    fails.append(f"{tag}: 恢复后成就比无故障升级少 {len(set(ref['ach']) - set(r['final_ach']))} 个")
                if r["final"]["owned"] != len(ref["owned"]) or r["final"]["games"] != ref["games"]:
                    fails.append(f"{tag}: 恢复后称号 / 对局数不对 {r['final']} vs {len(ref['owned'])}/{ref['games']}")
                db = (r["final"]["balance"] or 0) - ref["balance"]
                if db > 0:
                    fails.append(f"{tag}: 恢复后余额比无故障升级多 {db}（重复发币）：{r['final_log'][-6:]}")
                elif db < 0:
                    notes.append(f"{tag}: 恢复后余额比无故障升级少 {-db}")
                if r["tmps"]:
                    notes.append(f"{tag}: 留下临时文件 {r['tmps']}")
    print(f"[failwrite_240] {total} 个故障用例，用时 {time.time() - t0:.0f}s")
    print(f"启动时未捕获异常（真 App 起不来）：{sum(len(v) for v in crashes.values())} 次，{len(crashes)} 个签名")
    for s, tags in crashes.items():
        print(f"  CRASH ×{len(tags)} {s}\n      例：{tags[:3]}")
    print(f"违反不变量：{len(fails)}")
    for f in fails:
        print("  FAIL:", f)
    print(f"记录：{len(notes)}")
    for n in notes[:40]:
        print("  NOTE:", n)
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
