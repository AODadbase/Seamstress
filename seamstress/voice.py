"""赛后语音播报（2.1.2 R212）：一局结束后，你自己的 Discord 机器人进到**你当前所在的语音频道**，念 10–20 秒，然后离开。

只在软件开着的时候发生（软件里的后台线程按需连一次 Discord，播完就断开；没有常驻服务）。不用付费 AI、不用付费语音：
台词来自句子池（`voice_script.py`），声音来自系统自带的语音（`tts.py`）。
2.1.4（R214）：设置里可以切到"AI 版"（`ai_voice.py`：DeepSeek 写词 + Azure 配音，用户自备 key）；默认仍是上面的经典版，
AI 环节任何一步失败都退回经典版，只在 `make_clip` / `choose` / `preview` / `status` 里接了几处。

流程（`VoiceCast.after_game`，整个过程在后台线程里，不挡战报，任何一步失败都只是这一局不播）：
1. 设置里开了"语音播报"、这一局符合"只在胜利 / 失败 / 都播"、这一局有评分（不是重开 / 训练模式）；
2. 生成台词 → 用系统声音合成 → 48 kHz 双声道 PCM（合成后实测超过 20 秒 → 收紧预算重排一次，再超就加快语速）；
3. 用设置里的机器人 token 连一次 Discord 网关（意图只要 GUILDS + GUILD_VOICE_STATES，都不是特权意图），在机器人所在的服务器里
   找你（Discord 用户 ID）现在在哪个语音频道；你不在语音里 → 安静跳过；
4. 机器人已经在那个服务器的语音频道里（队友的 Seamstress 用同一个机器人正在播）→ 跳过；没有"连接 / 说话"权限 → 跳过并在设置页说明；
5. 进频道（自己闭麦听不见别人：self_deaf）→ 等 DAVE 端到端加密就绪 → 放完 → 离开 → 断开网关。
   整个过程最多 `DEADLINE_S` 秒（含连接），超时就断开。

**先发战报，再播**（R212 fix）：PostGame 在 Discord 文字战报（主消息）发完之后才调 `after_game`，播报从不拖战报。
**一局一个语音频道只播一次**（R212 fix，几个队友各用各的机器人时）：
- 战报去重输给了别人（同一局、同一个文字频道，中转回 dup）→ 赢了的那台电脑来播，这里安静跳过；
- 中转支持语音认领（/ping 的 `discord_voice`）→ 进频道前向中转认领"这个语音频道 + 这一局"，先到的播，其余安静跳过；
  旧中转（没有这个字段）或认领出错 → 和以前一样（按名单错开 + "机器人已在频道就跳过"）。

Discord 语音从 2026-03-01 起只支持端到端加密（DAVE）：用 discord.py ≥ 2.7 + `davey`（DAVE 的实现）+ PyNaCl（传输加密）+ libopus
（编码；直接用 pygame-ce 安装包里自带的那一份）。这些都是可选依赖：缺任何一个，语音播报在设置页显示"缺少组件"，其余功能照常。

你的 Discord 用户 ID：设置页有"从 Discord 读取"按钮——向本机正在运行的 Discord 桌面版（本地 IPC，和"正在玩"状态用的是同一个
接口）问一下当前登录的是谁，只读用户 ID，不需要授权、不改任何东西；没装桌面版 / 用网页版时手动粘贴（开发者模式 → 右键头像 → 复制用户 ID）。
开着语音播报但还没填 ID 的时候，第一次播报前也会自动问一次。

2.2 flow：战报可以改用官方机器人（discord_mode = "official"），但**官方机器人做不了语音**——语音是这里在本机用机器人 token
连网关，官方 token 只在官方中转里。官方模式下没填自己的机器人 token → status() 的 official_no_voice = True（设置页据此说明
"语音播报要用自己的机器人"），run() 照旧是 no_token。中转那边 /discord/voice 对 Link 一律 501 official_no_voice。
"""
from __future__ import annotations

import asyncio
import base64
import ctypes.util
import glob
import io
import json
import logging
import os
import re
import socket
import struct
import sys
import threading
import time
import uuid

from . import ai_voice as AI, tts, voice_script as VS

log = logging.getLogger(__name__)

DEADLINE_S = 40.0            # 一次播报（含合成、连网关、进频道、念完、离开）最多这么久
READY_S = 10.0               # 登录 + 收到服务器列表
CONNECT_S = 10.0             # 进语音频道
DAVE_WAIT_S = 6.0            # 进频道后最多等端到端加密就绪这么久（频道里人多时 MLS 加人要久一点；等不到就不放）
LEAVE_S = 3.0
QUIT_LEAVE_S = 0.6           # 退出软件时：离开频道 / 关网关各最多等这么久（整个收尾约 2 秒内，机器人不会留在频道里）
ABORT_PHASES = ("ChampSelect", "GameStart", "InProgress")   # 新的一局开始了（选英雄 / 载入 / 游戏中）→ 正在播的立刻停
MIN_GAP_S = 8.0              # 两次播报之间至少隔这么久（试播按钮连点）
STAGGER_S = 3.0              # 同一局里有几个人都开着播报：按名单顺序各晚这么久，先到的播，后到的看到机器人已在频道里就跳过
STAGGER_MAX = 6.0
SNOWFLAKE_RE = re.compile(r"^\d{15,21}$")
TOKEN_RE = re.compile(r"^[\w.-]{20,200}$")
WHEN = ("both", "win", "loss")
# 一次播报的结果代码（设置页"上一次："那一行按它取文案；skip:原因 一律显示成 skip）
RESULTS = ("ok", "not_in_voice", "busy", "no_permission", "bad_token", "timeout", "connect_failed", "play_failed", "gateway_error",
           "no_opus", "no_deps", "no_discord", "no_user", "no_voice", "no_token", "tts_failed", "too_soon", "error", "skip", "running",
           "not_first", "aborted", "no_e2ee")
CLAIM_S = 5.0                # 向中转认领语音频道最多等这么久（等不到 → 照常播）
# AI 语音 v2（设计页 §5.2）：稿子最长 40 秒，固定 40 秒的播放时限会把它截断。v2 的 AI 稿播放时限 = 音频秒数 + PLAY_OVERHEAD_S，
# 下限仍是 DEADLINE_S。PLAY_OVERHEAD_S 由现有常量相加，不手写：认领 + 进频道 + 等加密 + 离开 + 播完余量（CONNECT_S 仍只是进频道的超时）。
PLAY_MARGIN_S = 3.0
SLACK_S = 1.0                # 进频道的外层等待比 CONNECT_S 多等这么久；等播完时给离开留这么久（原来写死的 1 秒，抽成常量方便按比例测）
PLAY_OVERHEAD_S = CLAIM_S + CONNECT_S + DAVE_WAIT_S + LEAVE_S + PLAY_MARGIN_S      # 27 秒


def play_deadline_s(seconds: float, script=None, floor: float = DEADLINE_S, gateway: bool = False) -> float:
    """这次播报从声音好了开始最多多久。v2 的 AI 稿：max(floor, 音频秒数 + PLAY_OVERHEAD_S)；其余（经典版、v1、AI_VOICE_V2=0）固定 floor。
    gateway = 客户端每次新登网关（`session` 先等 READY_S）：这段也加上（云端常驻网关，`play_in` 不用等）。"""
    if not (script or {}).get("v2"):
        return floor
    return max(floor, float(seconds or 0) + PLAY_OVERHEAD_S + (READY_S if gateway else 0.0))
LANGS = ("auto", "zh", "en")
# Discord 权限位：查看频道 1024 + 连接 1048576 + 说话 2097152；加上文字战报原有的 发送消息 2048 + 嵌入链接 16384 + 附加文件 32768
VOICE_PERMS = 1024 + 1048576 + 2097152
INVITE_PERMS = VOICE_PERMS + 2048 + 16384 + 32768


# ---------------------------------------------------------------- 依赖
def _opus_candidates() -> list:
    """libopus 在哪：安装包里的 voice/（spec 从 pygame-ce 复制）→ pygame-ce 自带的那份 → discord.py 自带的（Windows）→ 系统的。"""
    from . import config
    out = []
    base = config.resource_dir()
    for pat in ("libopus*.dll", "opus*.dll", "libopus*.dylib", "libopus*.so*"):
        out += sorted(glob.glob(os.path.join(base, "voice", pat)))
    try:
        import importlib.util
        spec = importlib.util.find_spec("pygame")
        if spec and spec.origin:
            pg = os.path.dirname(spec.origin)
            for pat in (os.path.join(pg, "libopus*.dll"), os.path.join(pg, ".dylibs", "libopus*.dylib"),
                        os.path.join(os.path.dirname(pg), "pygame_ce.libs", "libopus*.so*"), os.path.join(base, "libopus*.dll")):
                out += sorted(glob.glob(pat))
    except Exception:
        pass
    try:
        import importlib.util
        spec = importlib.util.find_spec("discord")
        if spec and spec.origin:
            out += sorted(glob.glob(os.path.join(os.path.dirname(spec.origin), "bin", "libopus-0.x64.dll" if sys.maxsize > 2 ** 32
                                                 else "libopus-0.x86.dll")))
    except Exception:
        pass
    sysopus = ctypes.util.find_library("opus")
    if sysopus:
        out.append(sysopus)
    return list(dict.fromkeys(out))


def load_opus(lib) -> bool:
    try:
        if lib.opus.is_loaded():
            return True
    except Exception:
        return False
    for path in _opus_candidates():
        try:
            lib.opus.load_opus(path)
            if lib.opus.is_loaded():
                log.info("语音编码库：%s", os.path.basename(path))
                return True
        except Exception:
            log.debug("libopus 加载失败：%s", path, exc_info=True)
    return False


def deps() -> dict:
    """{discord, nacl, davey, opus}: 能不能用。只检查、不连网。"""
    out = {"discord": False, "nacl": False, "davey": False, "opus": False}
    try:
        import discord                                     # noqa: F401
        out["discord"] = tuple(int(x) for x in re.findall(r"\d+", discord.__version__)[:2]) >= (2, 7)
    except Exception:
        return out
    try:
        import nacl.secret                                 # noqa: F401
        out["nacl"] = True
    except Exception:
        pass
    try:
        import davey                                       # noqa: F401
        out["davey"] = davey_ok(davey)
    except Exception:
        pass
    try:
        import discord
        out["opus"] = load_opus(discord)
    except Exception:
        pass
    return out


def _code_names(obj, seen=None) -> set:
    """一个模块 / 类 / 函数里（含嵌套函数）用到的所有名字。只看字节码，打包后没有源码也能查。"""
    seen = seen if seen is not None else set()
    out: set = set()
    if id(obj) in seen:
        return out
    seen.add(id(obj))
    code = getattr(obj, "__code__", None) or (obj if hasattr(obj, "co_names") else None)
    if code is not None:
        out |= set(code.co_names)
        for c in code.co_consts:
            if hasattr(c, "co_names"):
                out |= _code_names(c, seen)
        return out
    for v in list(vars(obj).values()) if hasattr(obj, "__dict__") else ():
        v = getattr(v, "__func__", None) or getattr(v, "fget", None) or v
        if callable(v) or hasattr(v, "__code__") or isinstance(v, type):
            if getattr(v, "__module__", None) == getattr(obj, "__module__", getattr(obj, "__name__", None)) or \
                    getattr(v, "__module__", None) == getattr(obj, "__name__", None):
                out |= _code_names(v, seen)
    return out


def davey_ok(davey=None, discord_mods=None) -> bool:
    """davey 和 discord.py 配不配（2026-12-19 修"进了频道却没声音"）：davey 0.2 起 process_commit / process_welcome 不再自己切换
    加密密钥，要调用方再调 prepare_transition / execute_transition；discord.py 2.7.1 是照 0.1 写的，从来不调 → DAVE 永远不就绪，
    机器人发出去的是不加密的声音，Discord 客户端直接丢掉（绿圈亮着但没人听得见，也不报错）。
    → davey 没有 prepare_transition（0.1.x），或者 discord.py 的语音代码里确实调了它（以后支持 0.2 的版本）才算能用。"""
    try:
        if davey is None:
            import davey
        if not hasattr(getattr(davey, "DaveSession", None), "prepare_transition"):
            return True
        if discord_mods is None:
            import discord.gateway
            import discord.voice_state
            discord_mods = (discord.gateway, discord.voice_state)
        names: set = set()
        for m in discord_mods:
            names |= _code_names(m)
        ok = "prepare_transition" in names
        if not ok:
            log.warning("davey %s 和 discord.py 不配（discord.py 不调用 prepare_transition，机器人会没有声音）：请装 davey==0.1.7",
                        getattr(davey, "__version__", "?"))
        return ok
    except Exception:
        log.debug("检查 davey 兼容性出错", exc_info=True)   # 查不出来就当能用：不把能播的环境误判成缺组件
        return True


# ---------------------------------------------------------------- 本机 Discord 客户端：当前登录的用户 ID（本地 IPC）
def app_id_from_token(token: str) -> str:
    """机器人 token 的第一段是机器人用户 ID 的 base64；机器人用户 ID = 应用 ID。"""
    head = str(token or "").strip().split(".")[0]
    try:
        s = base64.b64decode(head + "=" * (-len(head) % 4), validate=False).decode("ascii", "ignore")
    except Exception:
        return ""
    return s if SNOWFLAKE_RE.match(s) else ""


def _ipc_paths() -> list:
    if sys.platform == "win32":
        return [rf"\\?\pipe\discord-ipc-{i}" for i in range(10)]
    bases = [os.environ.get(k) for k in ("XDG_RUNTIME_DIR", "TMPDIR", "TMP", "TEMP")]
    if sys.platform == "darwin":                     # 从访达启动时 TMPDIR 可能没传进来：直接问系统的用户临时目录
        try:
            bases.append(os.confstr("CS_DARWIN_USER_TEMP_DIR"))
        except (ValueError, OSError, AttributeError):
            pass
    bases.append("/tmp")
    out = []
    for b in [b for b in bases if b]:
        for sub in ("", "app/com.discordapp.Discord", "snap.discord"):
            for i in range(10):
                out.append(os.path.join(b, sub, f"discord-ipc-{i}"))
    return list(dict.fromkeys(out))


class _Pipe:
    """Windows 命名管道 / Unix 套接字的最小读写封装。"""

    def __init__(self, path: str, timeout: float):
        self.sock = self.f = None
        if sys.platform == "win32":
            self.f = open(path, "r+b", buffering=0)
        else:
            self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.sock.settimeout(timeout)
            self.sock.connect(path)

    def write(self, b: bytes) -> None:
        if self.f is not None:
            self.f.write(b)
        else:
            self.sock.sendall(b)

    def read(self, n: int) -> bytes:
        out = b""
        while len(out) < n:
            chunk = self.f.read(n - len(out)) if self.f is not None else self.sock.recv(n - len(out))
            if not chunk:
                raise EOFError
            out += chunk
        return out

    def close(self) -> None:
        try:
            (self.f or self.sock).close()
        except Exception:
            pass


def _frame(op: int, payload: dict) -> bytes:
    b = json.dumps(payload).encode("utf-8")
    return struct.pack("<II", op, len(b)) + b


IPC_TIMEOUT_S = 2.0          # "从 Discord 读取"整个过程最多等这么久（含 Windows 命名管道的阻塞打开 / 读）
_ipc_busy = threading.Event()  # 上一次读取还卡在后台：不再叠新的线程，直接当"读不到"


def ipc_user(client_id: str, timeout: float = IPC_TIMEOUT_S, opener=None) -> dict:
    """问本机的 Discord 桌面版当前登录的是谁 → {"id", "name"}；没开 / 问不到 / 超时 → {}。只做握手（不授权、不改状态），读完就断开。
    R212 fix S5：Windows 的命名管道用阻塞的 open() / read()，被别的程序（arRPC 之类）占着又不回话时会一直卡住 → 整个读取放到
    后台线程里，最多等 timeout（≤ 2 秒）；卡住的那个线程留在后台自生自灭，之后的读取在它结束前直接返回 {}，播报不会被挡住。"""
    if not SNOWFLAKE_RE.match(str(client_id or "")):
        return {}
    timeout = max(0.1, min(IPC_TIMEOUT_S, float(timeout or IPC_TIMEOUT_S)))
    if _ipc_busy.is_set():
        log.info("Discord 本地接口上一次读取还没结束，这次跳过")
        return {}
    out: list = []

    def work():
        try:
            out.append(_ipc_user(client_id, timeout, opener))
        except Exception:
            log.debug("Discord 本地接口读取出错", exc_info=True)
        finally:
            _ipc_busy.clear()
    _ipc_busy.set()
    th = threading.Thread(target=work, name="discord-ipc", daemon=True)
    th.start()
    th.join(timeout + 0.2)
    if th.is_alive():
        log.info("Discord 本地接口 %.1f 秒内没有回应，跳过", timeout)
        return {}
    return out[0] if out else {}


def _ipc_user(client_id: str, timeout: float, opener=None) -> dict:
    custom = opener is not None
    opener = opener or (lambda p: _Pipe(p, timeout))
    t_end = time.monotonic() + timeout
    for path in _ipc_paths():
        if time.monotonic() > t_end:
            break
        if sys.platform != "win32" and not custom and not os.path.exists(path):
            continue
        try:
            pipe = opener(path)
        except Exception:
            continue
        try:
            pipe.write(_frame(0, {"v": 1, "client_id": str(client_id), "nonce": str(uuid.uuid4())}))
            op, n = struct.unpack("<II", pipe.read(8))
            data = json.loads(pipe.read(n).decode("utf-8")) if 0 < n < 1 << 20 else {}
            user = ((data or {}).get("data") or {}).get("user") or {}
            if op == 1 and data.get("evt") == "READY" and SNOWFLAKE_RE.match(str(user.get("id") or "")):
                name = str(user.get("global_name") or user.get("username") or "")
                return {"id": str(user["id"]), "name": name}
            log.info("Discord 本地接口没有给出用户（op %s）", op)
            return {}
        except Exception:
            log.debug("Discord 本地接口读取失败：%s", path, exc_info=True)
        finally:
            try:
                pipe.write(_frame(2, {}))
            except Exception:
                pass
            pipe.close()
    return {}


# ---------------------------------------------------------------- 一次语音连接（asyncio；lib = discord 模块或测试用的假模块）
def find_channel(guilds, user_id: int):
    """机器人所在的服务器里，这个用户现在在哪个语音频道 → (guild, channel)；不在 → (None, None)。"""
    for g in guilds or ():
        vs = None
        try:
            vs = g._voice_state_for(user_id)
        except Exception:
            m = g.get_member(user_id) if hasattr(g, "get_member") else None
            vs = getattr(m, "voice", None)
        ch = getattr(vs, "channel", None)
        if ch is not None:
            return g, ch
    return None, None


def _bot_busy(guild, bot_id: int) -> bool:
    try:
        vs = guild._voice_state_for(bot_id)
    except Exception:
        vs = getattr(getattr(guild, "me", None), "voice", None)
    return getattr(vs, "channel", None) is not None


async def _wait_ready(client) -> None:
    """discord.py 在 start() 里登录时才建好"就绪"事件；在那之前调 wait_until_ready 会抛 RuntimeError → 稍等再试。"""
    while True:
        try:
            await client.wait_until_ready()
            return
        except RuntimeError:
            await asyncio.sleep(0.05)


def _call_claim(claim, ch: str, guild: str):
    """claim(语音频道) 或 claim(语音频道, 服务器)（R212 fix S6：中转按服务器 + 频道 + 对局认领）。"""
    import inspect
    try:
        n = len(inspect.signature(claim).parameters)
    except (TypeError, ValueError):
        n = 1
    return claim(ch, guild) if n >= 2 else claim(ch)


async def session(lib, token: str, user_id: int, pcm: bytes, seconds: float, deadline: float, claim=None, ctl=None) -> str:
    """连网关 → 找人 → 进频道 → 放 → 离开。返回结果代码（ok / not_in_voice / busy / no_permission / bad_token / timeout /
    connect_failed / play_failed / gateway_error / no_opus / not_first / no_e2ee）。deadline = time.monotonic() 的截止时刻。
    claim(语音频道 id) → False = 这一局别人已经在这个频道播了（安静跳过）；在确认有权限之后、进频道之前问（同步函数，放到线程里跑）。
    ctl：`broadcast` 的控制字典；中途被取消（`VoiceCast.abort`）时 finally 照样停播、离开频道、关网关，等待上限是 ctl["leave_s"]。
    云端机器人（cloudbot/，常驻、已经连着网关）不走这里：直接调 `play_in`（进频道 → 放 → 离开那一段，和这里同一份代码）。"""
    ctl = ctl if ctl is not None else {}
    def left() -> float:
        return max(0.1, deadline - time.monotonic())

    if not load_opus(lib):
        return "no_opus"
    intents = lib.Intents.none()
    intents.guilds = True
    intents.voice_states = True
    client = lib.Client(intents=intents)
    runner = asyncio.ensure_future(client.start(token))
    try:
        ready = asyncio.ensure_future(_wait_ready(client))
        done, _p = await asyncio.wait({ready, runner}, timeout=min(READY_S, left()), return_when=asyncio.FIRST_COMPLETED)
        if ready not in done:
            ready.cancel()
            if runner in done:
                exc = runner.exception()
                if isinstance(exc, getattr(lib, "LoginFailure", ())):
                    return "bad_token"
                log.info("语音播报：网关连接失败：%r", exc)
                return "gateway_error"
            return "timeout"
        guild, ch = find_channel(client.guilds, int(user_id))
        if ch is None:
            return "not_in_voice"
        return await play_in(lib, guild, ch, client.user.id, pcm, seconds, deadline, claim, ctl)
    finally:
        try:
            await asyncio.wait_for(client.close(), timeout=ctl.get("leave_s", LEAVE_S))
        except BaseException:
            log.debug("关闭网关连接出错", exc_info=True)
        if not runner.done():
            runner.cancel()
        try:
            await asyncio.wait_for(asyncio.gather(runner, return_exceptions=True), timeout=min(1.0, ctl.get("leave_s", LEAVE_S)))
        except BaseException:
            pass


async def play_in(lib, guild, ch, bot_id: int, pcm: bytes, seconds: float, deadline: float, claim=None, ctl=None) -> str:
    """已经连着网关时的一次播报：机器人已在这个服务器的语音里 → busy；没有"连接 / 说话"权限 → no_permission；
    claim（可选）→ False = not_first；进频道（self_deaf）→ 等 DAVE 就绪 → 放完 → 离开（finally 里一定离开）。
    客户端的 `session` 和云端机器人（cloudbot/main.py，用常驻的那条网关连接，不再新开）共用。返回结果代码同 `session`。"""
    ctl = ctl if ctl is not None else {}
    def left() -> float:
        return max(0.1, deadline - time.monotonic())

    if not load_opus(lib):
        return "no_opus"
    vc = None
    playing = False
    try:
        if _bot_busy(guild, bot_id):
            return "busy"
        try:
            perms = ch.permissions_for(guild.me)
            if not (perms.connect and perms.speak):
                return "no_permission"
        except Exception:
            log.debug("读不到语音频道权限", exc_info=True)
        if claim is not None:
            try:
                gid = str(getattr(guild, "id", "") or "")
                speak = await asyncio.wait_for(asyncio.get_running_loop().run_in_executor(
                    None, _call_claim, claim, str(getattr(ch, "id", "")), gid), timeout=min(CLAIM_S, left()))
            except Exception:
                log.info("语音播报：向中转认领语音频道没有结果，照常播", exc_info=True)
                speak = True
            if speak is False:
                return "not_first"
        try:
            vc = await asyncio.wait_for(ch.connect(timeout=min(CONNECT_S, left()), reconnect=False, self_deaf=True),
                                        timeout=min(CONNECT_S + SLACK_S, left()))
        except asyncio.TimeoutError:
            return "timeout"
        except Exception as e:
            log.info("语音播报：进不了语音频道：%r", e)
            return "connect_failed"
        t_dave = time.monotonic() + min(DAVE_WAIT_S, left())
        conn = getattr(vc, "_connection", None)
        while conn is not None and time.monotonic() < t_dave:
            if not getattr(conn, "dave_protocol_version", 0) or getattr(conn, "can_encrypt", True):
                break
            await asyncio.sleep(0.1)
        if conn is not None and getattr(conn, "dave_protocol_version", 0) and not getattr(conn, "can_encrypt", True):
            # 频道要端到端加密但还没就绪：这时放出去的是不加密的声音，Discord 客户端会直接丢掉（机器人绿圈亮着却没人听得见）
            # → 不放，离开，记下原因（2026-12-19：davey 0.2 + discord.py 2.7.1 就是这样，机器人在频道里干坐半分钟）
            log.warning("语音播报：端到端加密（DAVE）%.0f 秒内没有就绪，不放（放了也听不见）", DAVE_WAIT_S)
            return "no_e2ee"
        loop = asyncio.get_running_loop()
        finished = asyncio.Event()
        err: list = []

        def after(e=None):
            if e:
                err.append(e)
            loop.call_soon_threadsafe(finished.set)
        try:
            vc.play(lib.PCMAudio(io.BytesIO(pcm)), after=after)
            playing = True
        except Exception as e:
            log.info("语音播报：放不出来：%r", e)
            return "play_failed"
        try:
            await asyncio.wait_for(finished.wait(), timeout=max(0.1, min(seconds + 3.0, left() - SLACK_S)))
            playing = False
        except asyncio.TimeoutError:
            playing = False
            try:
                vc.stop()
            except Exception:
                pass
            return "timeout"
        if err:
            log.info("语音播报：播放出错：%r", err[0])
            return "play_failed"
        return "ok"
    finally:
        if vc is not None:
            if playing:
                try:
                    vc.stop()                                  # 被取消（中止）时还在放：先停声音，再离开
                except Exception:
                    pass
            try:
                await asyncio.wait_for(vc.disconnect(force=True), timeout=ctl.get("leave_s", LEAVE_S))
            except BaseException:
                log.debug("离开语音频道出错", exc_info=True)


def broadcast(token: str, user_id, pcm: bytes, seconds: float, deadline: float, lib=None, claim=None, ctl=None) -> str:
    """在当前线程里新开一个事件循环跑一次 `session`，到 deadline 为止。
    ctl（可选）：{"abort": threading.Event}；这里把事件循环和任务登记进去（"loop" / "task"），别的线程用 `cancel(ctl)` 叫停 → "aborted"。"""
    if lib is None:
        try:
            import discord as lib
        except Exception:
            return "no_discord"
    ctl = ctl if ctl is not None else {}
    loop = asyncio.new_event_loop()
    try:
        task = loop.create_task(session(lib, token, int(user_id), pcm, seconds, deadline, claim, ctl))
        ctl["loop"], ctl["task"] = loop, task
        ev = ctl.get("abort")
        if ev is not None and ev.is_set():                 # 登记之前就被叫停了
            task.cancel()
        return loop.run_until_complete(asyncio.wait_for(task, timeout=max(0.5, deadline - time.monotonic())))
    except asyncio.CancelledError:
        log.info("语音播报：已中止（%s）", ctl.get("why") or "abort")
        return "aborted"
    except asyncio.TimeoutError:
        return "timeout"
    except Exception:
        log.warning("语音播报出错", exc_info=True)
        return "error"
    finally:
        try:
            pending = [t for t in asyncio.all_tasks(loop) if not t.done()]
            for t in pending:
                t.cancel()
            if pending:
                loop.run_until_complete(asyncio.wait(pending, timeout=min(1.0, ctl.get("leave_s", LEAVE_S))))
        except BaseException:
            pass
        ctl.pop("task", None)
        ctl.pop("loop", None)
        loop.close()


def cancel(ctl: dict, why: str = "", quick: bool = False) -> bool:
    """从别的线程叫停 `broadcast`：取消会话任务（finally 里停播、离开频道、关网关）。quick = 退出软件：收尾等待缩短到约 2 秒。
    → 有没有正在跑的会话。"""
    if not ctl:
        return False
    ctl["why"] = why
    if quick:
        ctl["leave_s"] = QUIT_LEAVE_S
    ev = ctl.get("abort")
    if ev is not None:
        ev.set()
    loop, task = ctl.get("loop"), ctl.get("task")
    if loop is None or task is None:
        return False
    try:
        loop.call_soon_threadsafe(task.cancel)
        return True
    except RuntimeError:                                   # 循环已经关了：会话刚好结束
        return False


# ---------------------------------------------------------------- 设置与编排
def settings(g: dict) -> dict:
    """设置页的语音键 → 收好形状的值。"""
    g = g or {}
    vol = g.get("voice_volume", 0.8)
    try:
        vol = max(0.0, min(1.0, float(vol)))
    except (TypeError, ValueError):
        vol = 0.8
    return {"on": bool(g.get("voice_enabled")), "user": str(g.get("voice_user_id") or "").strip(),
            "voice": str(g.get("voice_name") or ""), "volume": vol,
            "when": g.get("voice_when") if g.get("voice_when") in WHEN else "both",
            "lang": g.get("voice_lang") if g.get("voice_lang") in LANGS else "auto",
            "token": str(g.get("discord_bot_token") or "").strip()}


def script_lang(g: dict, vs: list | None = None) -> tuple:
    """台词用什么语言 → (lang, 原因)。auto = 跟界面语言（中文界面 → 中文；其他 → 英文）；中文没有可用的声音 → 英文（原因 no_zh）。"""
    s = settings(g)
    want = s["lang"] if s["lang"] != "auto" else ("zh" if str((g or {}).get("language") or "zh").startswith("zh") else "en")
    if vs is not None and want == "zh" and tts.pick(vs, "zh") is None and s["lang"] == "auto" and tts.pick(vs, "en") is not None:
        return "en", "no_zh"
    return want, ""


class VoiceCast:
    """App 里唯一的语音播报实例。after_game 在 PostGame.handle 里调；其余给设置页。"""

    def __init__(self, cfg, lib=None, engine=None, save=None, usage=None):
        self.cfg = cfg
        self.lib = lib                    # 测试注入的假 discord；None = 用到时再导入
        self._engine = engine             # 测试注入的假 TTS 引擎
        self._save = save                 # (dict) -> None：把学到的用户 ID 存进设置
        self.lock = threading.Lock()
        # 共享状态（`view()` 出来的副本也读写同一份）：最近一次 {"t", "code", "text", "game_id", "seconds"}、是否在播、上次开播时刻
        self.state: dict = {"last": {}, "running": False, "t_last": 0.0, "ctl": {}}
        self.speed: dict = {}             # 声音 id → 实测语速系数（念得比估计快 > 1）
        self.caps = None                  # 测试注入：relay → /ping 的能力 {"voice": bool}；None = 真的去问中转
        self._usage = usage               # R214：AI 版的每日用量（ai_voice.Usage）；None = 数据目录里那一份（进程里共用一个对象）

    VIEW_KEYS = ("voice_enabled", "voice_user_id", "voice_name", "voice_lang", "voice_volume", "voice_when", "discord_bot_token",
                 "discord_app_id", "language", "discord_mode",
                 "voice_engine_mode", "ai_deepseek_key", "ai_azure_key", "ai_azure_region", "ai_azure_voice", "ai_daily_cap")

    def view(self, over: dict | None):
        """设置页还没保存的值（草稿）叠在当前设置上的副本：试听 / 状态 / 试播用；锁、语速、最近结果和原对象共用。"""
        over = {k: v for k, v in (over or {}).items() if k in self.VIEW_KEYS}
        if not over:
            return self
        import copy
        import types
        v = copy.copy(self)
        v.cfg = types.SimpleNamespace(general={**self.cfg.general, **over})
        return v

    @property
    def last(self) -> dict:
        return self.state["last"]

    @property
    def running(self) -> bool:
        return self.state["running"]

    # ---- 声音
    def engine(self):
        return self._engine if self._engine is not None else tts.engine()

    def voices(self) -> list:
        eng = self.engine()
        return tts.voices(eng) if self._engine is None else list(eng.voices())

    def choose(self) -> tuple:
        """(引擎, 声音, 台词语言, 原因)。没有可用的声音 → 声音为 None。
        R214：AI 版由 Azure 配音时，台词语言不看系统有没有中文声音（声音仍按这门语言挑，退回经典版时用）。"""
        if not self._ai_speaks():
            return self._choose_classic()
        g = self.cfg.general
        eng = self.engine()
        vs = self.voices() if eng is not None else []
        lang, why = script_lang(g, None)
        return eng, tts.pick(vs, lang, settings(g)["voice"]), lang, why

    # ---- AI 版（R214）
    def ai_settings(self) -> dict:
        return AI.settings(self.cfg.general)

    def ai_on(self) -> bool:
        return self.ai_settings()["mode"] == "ai"

    def _ai_speaks(self) -> bool:
        """AI 版而且 Azure 配好了：不需要系统声音。"""
        s = self.ai_settings()
        return s["mode"] == "ai" and AI.tts_ready(s)

    def usage(self):
        """每日用量。没注入时用 `AI.shared_usage`：view() 出来的副本和原对象是同一个对象、同一把锁（QA M3）。"""
        return self._usage if self._usage is not None else AI.shared_usage(AI.usage_path())

    def _reserve(self, kind: str, cap: int):
        """查上限并先记上一局 → (kind, 日期)；到上限 → None。用量文件出错不拦播报（→ 不记）。"""
        try:
            key = self.usage().try_reserve(kind, cap)
        except Exception:
            log.debug("AI 用量记不了", exc_info=True)
            return (kind, "")
        return (kind, key) if key else None

    def _release(self, hold) -> None:
        if hold and hold[1]:
            try:
                self.usage().release(*hold)
            except Exception:
                log.debug("AI 用量撤不回", exc_info=True)

    def _settle(self, script, code: str) -> None:
        """QA m1：一局只在真的播出去（code == ok）时算进上限；没播出去 → 撤回预先记的那一局（花掉的 token / 字数照记）。"""
        hold = (script or {}).pop("ai_hold", None)
        if hold and code != "ok":
            self._release(hold)

    def _spender(self):
        """→ spend(tok_in=, tok_out=, chars=)：累加用量；spend.spent = 花过钱没有。"""
        usage = self.usage()

        def spend(**n):
            spend.spent = True
            try:
                usage.add("", **n)
            except Exception:
                log.debug("AI 用量记不了", exc_info=True)
        spend.spent = False
        return spend

    def _ai_make(self, rep, lang: str, eng, voice, volume: float, kind: str, deadline: float | None) -> tuple:
        """AI 版的 make_clip。没填 DeepSeek key → 句子池台词；没填 Azure → 系统声音念。AI 台词好了但 Azure 失败 → 系统声音念
        AI 台词（和没填 Azure 一样，QA m7）。其余任何失败（包括意料之外的异常，QA M1）→ 这一局整个用经典版，
        原因记进 script["ai"]（ai_fallback:…）和 state["ai_fallback"]。
        上限：先预记一局（script["ai_hold"]）；没花钱就马上撤回，花了钱由调用者按结果 `_settle`。→ (script, clip)"""
        s = self.ai_settings()
        txt, spk = AI.text_ready(s), AI.tts_ready(s)
        sample = isinstance(rep, _SampleRep)
        hold, spend = None, self._spender()
        code = ""
        try:
            if not txt and not spk:
                raise AI.AIError("no_key", "no_key")
            if not spk and voice is None:
                raise AI.AIError("no_key", "no_voice")
            hold = self._reserve(kind, s["cap"])
            if hold is None:
                raise AI.AIError("cap", "cap")
            t_end = time.monotonic() + AI.budget_s(s)
            deadline = min(deadline, t_end) if deadline else t_end
            on_tok = lambda i, o: spend(tok_in=i, tok_out=o)       # noqa: E731
            if sample and txt:
                text = AI.ai_test_text(lang, s, deadline, on_tokens=on_tok)
                script = {"text": text, "ids": {}, "skip": ""}
            elif sample:
                script = {"text": SAMPLE[lang], "ids": {}, "skip": ""}
            elif txt:
                script = AI.ai_script(rep, lang, s, VS.TARGET_S, deadline, on_tokens=on_tok)
            else:
                script = VS.build(rep, lang)                       # 没填 DeepSeek key：句子池台词，Azure 念
            if script["skip"] or not script["text"]:
                self._release(hold)
                return script, None
            note = "ai" if txt and spk else ("ai_text" if txt else "ai_voice")
            clip = None
            if spk:
                try:
                    clip = AI.ai_clip(script["text"], lang, s, volume, deadline, on_chars=lambda n: spend(chars=n),
                                      max_s=AI.max_s_of(script))
                except Exception as e:
                    # AI 台词已经花了钱：有这门语言的系统声音就让它念 AI 台词；否则退回经典版
                    if not txt or voice is None or tts.lang_group(voice.lang) != tts.lang_group(lang):
                        raise
                    detail, code = (e.detail, e.code) if isinstance(e, AI.AIError) else ("error", "net")
                    self.state["ai_fallback"] = {"t": time.time(), "reason": detail, "error": code, "sys": True}
                    log.info("AI 语音：Azure 没念成（%s），系统声音念 AI 台词", detail)
                    note = "ai_text"
            if clip is None:                                       # 没填 Azure（或 Azure 失败）：系统声音念 AI 台词
                clip = self._synth(script["text"], voice, eng, volume)
                if clip.seconds > AI.max_s_of(script):             # v2 的 AI 稿按 AI_MAX_S：不然 30 秒的稿子每次都被加速
                    clip = self._synth(script["text"], voice, eng, volume, rate=2)
            return {**script, "ai": note, "ai_error": code, "ai_hold": self._keep(hold, spend)}, clip
        except AI.AIError as e:
            note, code = "ai_fallback:" + e.detail, e.code
        except Exception:
            log.info("AI 语音：意外的错误", exc_info=True)
            note, code = "ai_fallback:error", "net"
        self.state["ai_fallback"] = {"t": time.time(), "reason": note.split(":", 1)[1], "error": code}
        log.info("AI 语音：这一局用经典版（%s）", note)
        hold = self._keep(hold, spend)
        try:
            if spk:                                                # 语言 / 声音是按 Azure 挑的：按经典版重新挑
                eng, voice, lang, _why = self._choose_classic()
                if eng is None or voice is None:
                    raise RuntimeError("no system voice")
            script, clip = self._classic_clip(rep, lang, eng, voice, volume)
        except BaseException:
            self._release(hold)
            raise
        return {**script, "ai": note, "ai_error": code, "ai_hold": hold}, clip

    def _keep(self, hold, spend):
        """花过钱 → 预记的那一局留着（交给调用者按结果定）；没花钱 → 现在就撤回。"""
        if hold and not spend.spent:
            self._release(hold)
            return None
        return hold

    def _choose_classic(self) -> tuple:
        """2.1.2 的挑法：台词语言要有系统声音（没有中文声音 → 英文）。"""
        g = self.cfg.general
        eng = self.engine()
        vs = self.voices() if eng is not None else []
        lang, why = script_lang(g, vs)
        return eng, tts.pick(vs, lang, settings(g)["voice"]), lang, why

    def _synth(self, text: str, voice, eng, volume: float, rate: int = 0):
        """合成；这个声音合成不了（例如某些 OneCore 声音）→ 同一语言的下一个声音再试一次。"""
        try:
            return tts.synth(text, voice, eng, volume, rate)
        except Exception:
            alt = [v for v in self.voices() if v.id != voice.id and tts.lang_group(v.lang) == tts.lang_group(voice.lang)]
            if not alt:
                raise
            log.info("声音 %s 合成失败，改用 %s", voice.name, alt[0].name, exc_info=True)
            return tts.synth(text, alt[0], eng, volume, rate)

    def make_clip(self, rep, lang: str, eng, voice, volume: float, kind: str = "game", deadline: float | None = None) -> tuple:
        """台词 → 声音。R214：AI 版走 `_ai_make`（kind = game / preview 分开计每日上限；deadline = 整次播报的截止时刻）；
        经典版和 2.1.2 一样（`_classic_clip`）。→ (script, clip)"""
        if self.ai_on():
            return self._ai_make(rep, lang, eng, voice, volume, kind, deadline)
        return self._classic_clip(rep, lang, eng, voice, volume)

    def _classic_clip(self, rep, lang: str, eng, voice, volume: float) -> tuple:
        """台词 → 声音；实测超过 20 秒 → 按实测语速收紧预算重排一次；仍超 → 语速 +2 再合成一次。→ (script, clip)"""
        if isinstance(rep, _SampleRep):
            text = SAMPLE[lang]
            return {"text": text, "ids": {}, "skip": ""}, self._synth(text, voice, eng, volume)
        sp = self.speed.get(voice.id, 1.0)
        script = VS.build(rep, lang, speed=sp)
        if script["skip"] or not script["text"]:
            return script, None
        clip = self._synth(script["text"], voice, eng, volume)
        if script["est"] > 0 and clip.seconds > 0:
            ratio = (script["est"] * sp) / clip.seconds        # 估计（不带校正）÷ 实测
            self.speed[voice.id] = max(0.5, min(2.0, 0.5 * sp + 0.5 * ratio))
        if clip.seconds > VS.MAX_S:
            sp2 = self.speed.get(voice.id, sp)
            script2 = VS.build(rep, lang, speed=sp2, budget_s=VS.TARGET_S * VS.MAX_S / clip.seconds)
            if script2["text"] and script2["text"] != script["text"]:
                script, clip = script2, self._synth(script2["text"], voice, eng, volume)
            if clip.seconds > VS.MAX_S:
                clip = self._synth(script["text"], voice, eng, volume, rate=2)
        return script, clip

    # ---- 状态（设置页那一行）
    def status(self) -> dict:
        g = self.cfg.general
        s = settings(g)
        eng = self.engine()
        vs = self.voices() if eng is not None else []
        lang, why = script_lang(g, vs)
        v = tts.pick(vs, lang, s["voice"])
        d = deps() if self.lib is None else {"discord": True, "nacl": True, "davey": True, "opus": True}
        missing = []
        if not TOKEN_RE.match(s["token"]):
            missing.append("token")
        if not SNOWFLAKE_RE.match(s["user"]):
            missing.append("user")
        if not all(d.values()):
            missing.append("deps")
        speaks = self._ai_speaks()
        if speaks:
            lang, why = script_lang(g, None)
        if v is None and not speaks:
            missing.append("voice")
        return {"on": s["on"], "ready": s["on"] and not missing, "missing": missing, "deps": d,
                "engine": getattr(eng, "name", ""), "voices": [x.to_json() for x in vs], "voice": v.to_json() if v else None,
                "lang": lang, "lang_note": why, "no_zh": tts.pick(vs, "zh") is None, "user": s["user"],
                "invite_perms": INVITE_PERMS, "last": dict(self.last), "running": self.running, "ai": self.ai_status(lang),
                # 2.2 flow：战报用官方机器人、又没有自己的机器人 token → 语音播报做不了（官方机器人不做语音）
                "official_no_voice": str(g.get("discord_mode") or "") == "official" and not TOKEN_RE.match(s["token"])}

    def ai_status(self, lang: str = "zh") -> dict:
        """设置页 AI 那几行：开没开、两边 key 齐不齐、今天用了多少。**不含任何 key。**"""
        a = self.ai_settings()
        try:
            day = self.usage().day()
        except Exception:
            day = {k: 0 for k in AI.Usage.FIELDS}
        return {"mode": a["mode"], "text_ready": AI.text_ready(a), "tts_ready": AI.tts_ready(a), "cap": a["cap"],
                "used_today": AI.Usage.used(day), "reports_today": day.get("reports", 0), "preview_used_today": day["preview"], "preview_cap": AI.PREVIEW_CAP,
                "est_cny_today": AI.est_cny(day), "voice": AI.voice_for(a, lang), "voice_replaced": AI.voice_replaced(a),
                "last_fallback": dict(self.state["ai_fallback"]) if self.state.get("ai_fallback") else None}

    # ---- 用户 ID
    def detect_user(self, save: bool = True) -> dict:
        g = self.cfg.general
        cid = str(g.get("discord_app_id") or "").strip()
        if not SNOWFLAKE_RE.match(cid):
            cid = app_id_from_token(settings(g)["token"])
        u = ipc_user(cid)
        if u and save and self._save is not None:
            try:
                self._save({"voice_user_id": u["id"]})
            except Exception:
                log.debug("保存 Discord 用户 ID 失败", exc_info=True)
        return u

    # ---- 中止（R212 fix：新的一局开始 / 退出软件）
    def abort(self, why: str = "", wait: float = 0.0, quick: bool = False) -> bool:
        """叫停正在进行的播报（合成中、错开等待中、连接中、播放中都行）：停声音 → 离开频道 → 关网关。
        wait > 0：最多等这么久，直到收尾完成（退出软件时用，约 2 秒）。→ 当时有没有在播。没在播 = 什么也不做。"""
        if not self.running:
            return False
        ctl = self.state.get("ctl") or {}
        cancel(ctl, why, quick)
        log.info("语音播报：中止（%s）", why or "abort")
        if wait > 0 and self.lock.acquire(timeout=wait):
            self.lock.release()
        return True

    def on_phase(self, phase: str) -> None:
        """Watcher 的阶段变化：进入选英雄 / 载入 / 游戏中 → 中止正在播的（不再在新一局开头说话）。"""
        if phase in ABORT_PHASES:
            self.abort("phase:" + str(phase))

    def _aborted(self) -> bool:
        ev = (self.state.get("ctl") or {}).get("abort")
        return ev is not None and ev.is_set()

    # ---- 一局结束后
    def wanted(self, rep) -> str:
        """这一局要不要播："" = 要；否则原因（off / filtered / 台词的 skip 原因）。"""
        s = settings(self.cfg.general)
        if not s["on"]:
            return "off"
        if rep is None:
            return "nobody"
        if (s["when"] == "win" and not rep.win) or (s["when"] == "loss" and rep.win):
            return "filtered"
        return VS.eligible(rep)

    def after_game(self, rep, wait: bool = False) -> threading.Thread | None:
        """PostGame.handle 调：要播就开后台线程（不等它），立即返回。"""
        why = self.wanted(rep)
        if why:
            if why not in ("off", "filtered"):
                log.info("语音播报：这一局不播（%s）", why)
            return None
        th = threading.Thread(target=self.run, args=(rep,), name="voice-cast", daemon=True)
        th.start()
        if wait:
            th.join()
        return th

    def _stagger(self, rep) -> float:
        peers = sorted(str(x) for x in (getattr(rep, "peers", None) or ()) if x)
        me = next((p for p in rep.players if getattr(p, "me", False)), None)
        mine = str(getattr(me, "key", "") or "")
        if len(peers) < 2 or mine not in peers:
            return 0.0
        return min(STAGGER_MAX, STAGGER_S * peers.index(mine))

    def one_speaker(self, rep):
        """R212 fix：一局一个语音频道只播一次。→ (跳过?, claim)。
        中转支持语音认领 → claim(语音频道 id) 交给 session 在进频道前问；旧中转 → 战报去重输了（rep.report_msg["dup"]，
        同一局别人先发到了同一个文字频道）就让发出战报的那台电脑来播，这里跳过；都没有 → 照常播。"""
        gid = getattr(rep, "game_id", None)
        if not gid or getattr(rep, "sample", False):
            return False, None
        g = self.cfg.general
        from .config import relay_url
        relay = relay_url(g)                       # 2.2 flow：官方中转也接受自带机器人的语音认领（Bot token）
        voice_ok = False
        if relay.startswith("https://"):
            try:
                from . import discord_bot
                caps = self.caps(relay) if self.caps is not None else discord_bot.relay_caps(relay)
                voice_ok = bool((caps or {}).get("voice"))
            except Exception:
                log.debug("读不到中转能力", exc_info=True)
        if voice_ok:
            token = settings(g)["token"]

            def claim(ch: str, guild: str = ""):
                from . import discord_bot
                return discord_bot.voice_claim(relay, token, ch, str(gid), guild_id=guild)
            return False, claim
        dup = bool((getattr(rep, "report_msg", None) or {}).get("dup"))
        return dup, None

    def run(self, rep, test: bool = False) -> str:
        """一次完整播报（在调用者的线程里跑；after_game / 设置页的"现在试播"用后台线程调）。"""
        if not self.lock.acquire(blocking=False):
            return self._done("running", rep)
        self.state["ctl"] = ctl = {"abort": threading.Event()}
        self.state["running"] = True
        try:
            t0 = time.monotonic()
            deadline = t0 + DEADLINE_S
            if self.state["t_last"] and t0 - self.state["t_last"] < MIN_GAP_S:
                return self._done("too_soon", rep)
            s = settings(self.cfg.general)
            if not TOKEN_RE.match(s["token"]):
                return self._done("no_token", rep)
            user = s["user"]
            if not SNOWFLAKE_RE.match(user):
                user = (self.detect_user() or {}).get("id", "")
                if not user:
                    return self._done("no_user", rep)
            claim = None
            if not test:
                skip, claim = self.one_speaker(rep)
                if skip:
                    log.info("语音播报：这一局队友的 Seamstress 已经发了战报，由它来播，这里跳过")
                    return self._done("not_first", rep)
            eng, voice, lang, _why = self.choose()
            if (eng is None or voice is None) and not self._ai_speaks():
                return self._done("no_voice", rep)
            if self.lib is None and not all(deps().values()):
                return self._done("no_deps", rep)
            ai = self.ai_on()
            try:
                # AI 版：写词 + 配音有自己的时限（AI_BUDGET_S），不占播报的 DEADLINE_S（QA M2）
                script, clip = self.make_clip(rep, lang, eng, voice, s["volume"], kind="preview" if test else "game",
                                              deadline=None if ai else deadline)
            except Exception:
                log.warning("语音合成失败", exc_info=True)
                return self._done("tts_failed", rep)
            code = "error"
            try:
                if ai:                                                   # 台词和声音都好了：播报从现在开始计时（v2 的稿子按音频长度放宽）
                    deadline = time.monotonic() + play_deadline_s(clip.seconds if clip is not None else 0, script, gateway=True)
                if clip is None:
                    code = "skip:" + str(script.get("skip") or "empty")
                    return self._done(code, rep, ai=script.get("ai", ""), ai_error=script.get("ai_error", ""))
                wait = 0.0 if test else self._stagger(rep)
                if (wait and ctl["abort"].wait(wait)) or self._aborted():
                    code = "aborted"
                    return self._done(code, rep)
                self.state["t_last"] = time.monotonic()
                code = broadcast(s["token"], user, clip.pcm, clip.seconds, deadline, lib=self.lib, claim=claim, ctl=ctl)
            finally:
                self._settle(script, code)
            if code == "ok" and not test:
                VS.remember(rep, script)
            vname = clip.voice.name if clip.voice.engine == "azure" or voice is None else voice.name
            log.info("语音播报：%s（%.1f 秒，%s，%s）", code, clip.seconds, vname, lang)
            return self._done(code, rep, script["text"], clip.seconds, ai=script.get("ai", ""), ai_error=script.get("ai_error", ""))
        except Exception:
            log.warning("语音播报出错", exc_info=True)
            return self._done("error", rep)
        finally:
            self.state["running"] = False
            self.lock.release()

    def _done(self, code: str, rep, text: str = "", seconds: float = 0.0, ai: str = "", ai_error: str = "") -> str:
        """ai（R214，只在 AI 版有）：ai / ai_text / ai_voice / ai_fallback:原因；ai_error = 退回经典版时的短代码。"""
        if code != "running":
            self.state["last"] = {"t": time.time(), "code": code, "text": text, "seconds": round(seconds, 1),
                                  "game_id": getattr(rep, "game_id", None)}
            if ai:
                self.state["last"].update(ai=ai, ai_error=ai_error)
        return code

    # ---- 设置页
    def preview(self, rep=None) -> dict:
        """试听：用最近一局（没有就用固定的示例句）合成一遍，在本机放出来。→ {"ok", "text", "seconds", "voice", "error"}"""
        s = settings(self.cfg.general)
        eng, voice, lang, _why = self.choose()
        speaks = self._ai_speaks()
        if (eng is None or voice is None) and not speaks:
            return {"ok": False, "error": "no_voice"}
        script: dict = {}
        try:
            built = VS.build(rep, lang) if rep is not None else {"skip": "nobody"}
            if (built.get("skip") or not built.get("text")) and speaks:      # R214：AI 配音念示例句（计入试听次数）
                script, clip = self.make_clip(_SampleRep(self.cfg), lang, eng, voice, s["volume"], kind="preview")
                text = script["text"]
            elif built.get("skip") or not built.get("text"):
                text = SAMPLE[lang]
                clip = self._synth(text, voice, eng, s["volume"])
            else:
                script, clip = self.make_clip(rep, lang, eng, voice, s["volume"], kind="preview")
                text = script["text"]
        except Exception:
            log.info("试听合成失败", exc_info=True)
            return {"ok": False, "error": "tts_failed"}
        ok = tts.play_local(clip.pcm)
        vname = clip.voice.name if clip.voice.engine == "azure" or voice is None else voice.name
        out = {"ok": ok, "text": text, "seconds": round(clip.seconds, 1), "voice": vname, "error": "" if ok else "play_failed"}
        if script.get("ai"):
            out.update(ai=script["ai"], ai_error=script.get("ai_error", ""))
        return out

    def ai_voices(self) -> dict:
        """设置页"AI 声音"下拉框：用草稿里的 Azure key / 区域拉一次声音列表。→ {"ok", "voices", "error"}"""
        try:
            return {"ok": True, "voices": AI.azure_voices(self.ai_settings()), "error": ""}
        except AI.AIError as e:
            return {"ok": False, "voices": [], "error": e.code}
        except Exception:
            log.info("AI 声音列表出错", exc_info=True)
            return {"ok": False, "voices": [], "error": "net"}

    def ai_test(self, rep=None) -> dict:
        """设置页"测试 AI"：DeepSeek 写一次（有能播的最近一局就写这一局，否则写一句测试语）+ Azure 念一次，在本机放出来。
        只填了 Azure → Azure 念固定的测试句（QA m8）；只填了 DeepSeek → 系统声音念。
        不退回经典版：哪一步不行就直接报短代码。计入试听次数（每天 PREVIEW_CAP 次）。→ {"ok", "text", "seconds", "voice", "error"}"""
        fail = {"ok": False, "text": "", "seconds": 0.0, "voice": ""}
        a = self.ai_settings()
        txt, spk = AI.text_ready(a), AI.tts_ready(a)
        if not txt and not spk:
            return {**fail, "error": "no_key"}
        s = settings(self.cfg.general)
        eng, voice, lang, _why = self.choose()
        if not spk and (eng is None or voice is None):
            return {**fail, "error": "no_voice"}
        hold = self._reserve("preview", a["cap"])
        if hold is None:
            return {**fail, "error": "cap"}
        deadline = time.monotonic() + AI.budget_s(a)
        spend = self._spender()
        on_tok = lambda i, o: spend(tok_in=i, tok_out=o)          # noqa: E731
        try:
            script = None
            if not txt:
                text = SAMPLE[lang]
            elif rep is not None and not VS.eligible(rep):
                script = AI.ai_script(rep, lang, a, VS.TARGET_S, deadline, on_tokens=on_tok)
                text = script["text"]
            else:
                text = AI.ai_test_text(lang, a, deadline, on_tokens=on_tok)
            if spk:
                clip = AI.ai_clip(text, lang, a, s["volume"], deadline, on_chars=lambda n: spend(chars=n),
                                  max_s=AI.max_s_of(script))
            else:
                clip = self._synth(text, voice, eng, s["volume"])
        except AI.AIError as e:
            log.info("测试 AI：%s", e.detail)
            return {**fail, "error": e.code}
        except Exception:
            log.info("测试 AI 合成失败", exc_info=True)
            return {**fail, "error": "tts_failed"}
        finally:
            self._keep(hold, spend)
        ok = tts.play_local(clip.pcm)
        return {"ok": ok, "text": text, "seconds": round(clip.seconds, 1), "voice": clip.voice.name,
                "error": "" if ok else "play_failed"}

    def test(self, rep=None) -> dict:
        """设置页"现在试播一次"：后台线程走完整流程（不等）；结果看 status()["last"]。"""
        if self.running:
            return {"ok": False, "error": "running"}
        target = rep if rep is not None and not VS.eligible(rep) else _SampleRep(self.cfg)
        threading.Thread(target=self.run, args=(target, True), name="voice-test", daemon=True).start()
        return {"ok": True}


SAMPLE = {"zh": "语音播报测试。如果你在语音频道里听到这句话，说明机器人可以正常进频道说话了。",
          "en": "Voice broadcast test. If you can hear this in your voice channel, the bot can join and speak."}


class _SampleRep:
    """"现在试播"在还没有任何对局时用的假对局：只念固定的测试句。"""
    game_id = 0
    win = True
    peers = None
    players: list = []

    def __init__(self, cfg):
        self.cfg = cfg


def classic_clip(g: dict, rep, engine=None) -> tuple:
    """云端机器人（cloudbot/）用的经典版合成：按设置 g（language / voice_lang / voice_name / voice_volume）
    挑系统声音（Linux = espeak-ng）→ 台词 → 声音，和客户端 `VoiceCast._classic_clip` 同一套（含超过 20 秒重排）。
    → (script, clip | None)；没有可用的声音 → ({"skip": "no_voice", ...}, None)。AI 版不在这里（云端没有用户的 key）。"""
    import types
    vc = VoiceCast(types.SimpleNamespace(general=dict(g or {})), engine=engine)
    eng, voice, lang, _why = vc._choose_classic()
    if eng is None or voice is None:
        return {"text": "", "ids": {}, "skip": "no_voice"}, None
    return vc._classic_clip(rep, lang, eng, voice, settings(g)["volume"])


def cloud_clip(g: dict, rep, usage=None, engine=None) -> tuple:
    """云端机器人用：按设置 g 合成这一局 → (script, clip | None, settle)。
    g 里 voice_engine_mode = ai 时走和客户端同一套 AI 版（`VoiceCast.make_clip`：DeepSeek 写词、Azure 念；只填一个也行；
    任何失败 → 这一局用经典版 espeak-ng，原因在 script["ai"]），否则就是 `classic_clip`。
    usage：AI 每日用量（ai_voice.Usage，云端放在自己的数据目录里）；settle(code) 在播完后调，没播出去就撤回预记的那一局。"""
    import types
    vc = VoiceCast(types.SimpleNamespace(general=dict(g or {})), engine=engine, usage=usage)
    if not vc.ai_on():
        script, clip = classic_clip(g, rep, engine=engine)
        return script, clip, (lambda code: None)
    eng, voice, lang, _why = vc.choose()
    if (eng is None or voice is None) and not vc._ai_speaks():
        return {"text": "", "ids": {}, "skip": "no_voice"}, None, (lambda code: None)
    if not champs_known(rep, lang):
        # 2026-12-28：我方有人的英雄名读不出来（编号 0 / 新英雄 / 目录没加载）→ 不交给 AI（以前提示词里全是「英雄：未知」，
        # 模型说出过「这把我方都没有英雄」）。用经典版台词，同样交给云端的 Azure 念；不占 AI 每日局数
        script, clip = classic_clip(g, rep, engine=engine)
        script = dict(script, ai="ai_fallback:no_champ")
        return script, clip, (lambda code: None)
    script, clip = vc.make_clip(rep, lang, eng, voice, settings(g)["volume"], kind="game")
    return script, clip, (lambda code: vc._settle(script, code))


def champs_known(rep, lang: str) -> bool:
    """我方（squad）每个人的英雄名都念得出来？"#904" / "?" / 空 / 这门语言念不出来都算不知道。没有人 → False。"""
    from . import postgame as P, voice_script as VS
    try:
        team = [p for p in P.squad(rep) if not getattr(p, "afk", False) and not getattr(p, "bot", False)]   # 和 cast 同一批人
    except Exception:
        return False
    if not team:
        return False
    for p in team:
        raw = str(getattr(p, "champion", "") or "").strip()
        if not raw or raw.startswith("#") or raw == "?":
            return False
        if not VS.champ_spoken(raw, "zh" if str(lang or "").startswith("zh") else "en", getattr(p, "champion_id", 0)):
            return False
    return True
