"""语音播报第一阶段（素材改按 Riot ID 的哈希 rid- 对人）的新旧搭配（PM 复核 4）：
新软件配旧中转 / 旧云端、旧软件配新云端，都不能比改之前差。

改之前：真客户端的 puuid 是本机 UUID（36 位），pack() 永远打不出包 → 云端从来收不到素材。
所以「不比以前差」= 下面每种搭配要么照常念，要么和以前一样「没有素材」（普通队列走对局详情，2400 照旧不念），不能报错。"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)

import test_hextech_voice_relay as HX  # noqa: E402
import test_voice_phase1 as P1  # noqa: E402
from seamstress import voice_relay as VR  # noqa: E402


def old_vr():
    """改之前的 voice_relay（tests/fixtures 里的原样拷贝），挂在 seamstress 包下面，相对导入照常。"""
    path = os.path.join(HERE, "fixtures", "voice_relay_pre_p1.py")
    spec = importlib.util.spec_from_file_location("seamstress._voice_relay_pre_p1", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def relay_accepts(pack: dict) -> bool:
    """线上中转（relay/src/index.js，本 PR 没改）的 voiceReportOf：不合规返回 null。"""
    node = shutil.which("node")
    if not node:
        if os.environ.get("CI"):
            pytest.fail("CI 上没有 node：中转校验不能悄悄跳过")
        pytest.skip("没有 node")
    src = os.path.join(ROOT, "relay", "src", "index.js").replace("\\", "/")
    js = ("import {voiceReportOf} from 'file://" + ("/" if not src.startswith("/") else "") + src + "';"
          "let s='';process.stdin.on('data',d=>s+=d).on('end',()=>{"
          "process.stdout.write(JSON.stringify(voiceReportOf(JSON.parse(s))!==null));});")
    r = subprocess.run([node, "--input-type=module", "-e", js], input=json.dumps(pack), capture_output=True,
                       text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip() == "true"


def packs(mod, rep):
    v1 = mod.pack(rep)
    return v1, (mod.pack2(rep, v1) if v1 else None)


# ======================================================================= 新软件 → 中转（中转没改）
def test_new_client_pack_passes_the_unchanged_relay():
    v1, v2 = packs(VR, P1.lcu_rep())
    assert v1 and all(p["u"].startswith(VR.RID_PREFIX) for p in v1["p"])
    assert relay_accepts(v1)
    if v2:
        assert relay_accepts(v2)


# ======================================================================= 新软件 → 旧云端
def test_new_client_on_old_cloud_is_same_as_before():
    """旧云端只按 puuid 对人：rid- 键一个都对不上 → not_in_roster（不报错）。
    旧云端碰到 not_in_roster：普通队列接着走对局详情，2400 不念 —— 和以前「收不到素材」一样。"""
    old = old_vr()
    v1, _ = packs(VR, P1.lcu_rep())
    vr = old.parse(v1)
    assert vr is not None                                   # 旧云端的格式检查也认 rid- 键
    rep, why = old.rebuild(vr, HX.roster(), HX.GAME, 2400, linked=[HX.PA])
    assert rep is None and why == "not_in_roster"


# ======================================================================= 旧软件 → 新云端
def test_old_client_with_lcu_uuid_sends_nothing_as_before():
    """旧软件 + 真客户端（UUID puuid）：和以前一样打不出包，新云端照旧走对局详情。"""
    old = old_vr()
    assert old.pack(P1.lcu_rep()) is None


def test_old_client_puuid_pack_still_works_on_new_cloud():
    """旧软件如果拿到的是 Riot 接口的 puuid（测试数据 / 以后客户端改了格式）：新云端先按 puuid 原样对，照常念。"""
    old = old_vr()
    v1 = old.pack(HX.client_rep())
    assert v1 and not any(p["u"].startswith(VR.RID_PREFIX) for p in v1["p"])
    assert relay_accepts(v1)
    rep, why = VR.rebuild(VR.parse(v1), HX.roster(), HX.GAME, 2400, linked=[HX.PA])
    assert why == "" and rep is not None and len(rep.players) == len(v1["p"])
    # 和旧云端念出来的人一样
    rep_old, why_old = old.rebuild(old.parse(v1), HX.roster(), HX.GAME, 2400, linked=[HX.PA])
    assert why_old == "" and [p.puuid for p in rep.players] == [p.puuid for p in rep_old.players]
