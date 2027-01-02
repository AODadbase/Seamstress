"""AI 赛后语音（2.1.4 R214，可切换）：DeepSeek 写台词 + Azure 语音念出来，用户各自填自己的 key。

设置里的"播报版本"（`voice_engine_mode`）：
- classic（默认）：和 2.1.2 一样，句子池台词 + 系统声音，免费、离线；这个文件一行都不会走到。
- ai：DeepSeek 按这一局写一段约 20 秒的台词（不超过 `voice_script.MAX_S`），Azure 语音合成后照常进语音频道播。
  - 没填 DeepSeek key → 台词用句子池；没填 Azure key / 区域 → 系统声音念 AI 台词；
  - 任何 AI 环节失败（超时、HTTP 错误、输出不合格、到了每日上限）→ 这一局安静地退回经典版，原因记在
    `VoiceCast.status()["last"]["ai"]`（例如 `ai_fallback:cap`、`ai_fallback:text_http_401`），设置页那一行显示。

只用标准库 `urllib`（不加依赖）。key 只在本机设置里，只发给对应的服务商；日志、状态里一律不出现（`mask`）。

隐私：发给 DeepSeek 的只有战报本来就公开显示的东西：名字（念法）、英雄、我们这一队的先后顺序、称号、短评、胜负、模式、
击杀 / 死亡 / 助攻、强项 / 短板（维度名，不带任何数值）。评分口径（量纲、权重、基线、分数）一律不发、也不许念。

每日上限：按本机日期计数，存在数据目录的 `ai_usage.json`（`atomic` 写盘）。真实对局按 `ai_daily_cap`（默认 30，0 = 不限）；
试听 / 试播 / 测试 AI 另算，每天最多 `PREVIEW_CAP` 次，免得测着测着把钱花了。
"""
from __future__ import annotations

import html
import http.client
import io
import json
import logging
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.request
import wave
import zlib

from . import ai_blocklist, ai_facts, ai_numbers, atomic, tts, voice_script as VS
from .version import APP_VERSION

log = logging.getLogger(__name__)

MODES = ("classic", "ai")
UA = f"Seamstress/{APP_VERSION}"

# ---- DeepSeek（OpenAI 兼容）
DEEPSEEK_URL = "https://api.deepseek.com/chat/completions"
DEEPSEEK_MODEL = "deepseek-flash"            # V4.1 Flash；设置里有隐藏的 ai_deepseek_model 可以改（只在 config.toml 里）
# 关掉思考模式（默认开着：慢且贵）。已对照官方文档核实（2026-12-16）：https://api-docs.deepseek.com/guides/thinking_mode.md
# OpenAI 格式的请求体用 "thinking": {"type": "disabled"}；模型 id 是 deepseek-flash。不发 reasoning_effort。
DEEPSEEK_THINKING_OFF = {"thinking": {"type": "disabled"}}
MAX_TOKENS = 400
# DeepSeek 官方建议（https://api-docs.deepseek.com/quick_start/parameter_settings）：对话 1.3、创作 1.5。
# 语音稿规则多、字数硬，整段不合格就整段退回经典版：先 1.3；20 局 A/B 退回率不高于 1.3 再上 1.5
TEMPERATURE = 1.3

# ---- Azure 语音
AZURE_TTS_URL = "https://{region}.tts.speech.microsoft.com/cognitiveservices/v1"
AZURE_VOICES_URL = "https://{region}.tts.speech.microsoft.com/cognitiveservices/voices/list"
AZURE_FORMAT = "riff-24khz-16bit-mono-pcm"
DEFAULT_VOICES = {"zh": "zh-CN-YunxiNeural", "en": "en-US-AndrewNeural"}
ALT_VOICES = {"zh": "zh-CN-XiaoxiaoNeural", "en": "en-US-AvaNeural"}
# 声音白名单（George 12-20：只用听得懂的声音；PM RULING-ai-eval §6.2）：标准普通话、美式 / 英式英语的 Neural 真人声。
# 不要方言（辽宁、陕西、四川……）、童声（Xiaoshuang、Xiaoyou、Yunxia）、角色扮演、Multilingual / HD / Dragon。
# 设置页只列这些（`azure_voices` 和 Azure 区域里实际有的取交集）；存档里选了别的 → 按这门语言的默认声音念（`voice_for`）。
VOICE_WHITELIST = {
    "zh": ("zh-CN-YunxiNeural", "zh-CN-XiaoxiaoNeural", "zh-CN-YunjianNeural", "zh-CN-YunyangNeural",
           "zh-CN-XiaochenNeural", "zh-CN-YunfengNeural", "zh-CN-XiaohanNeural"),
    "en": ("en-US-AndrewNeural", "en-US-AvaNeural", "en-US-BrianNeural", "en-US-EmmaNeural", "en-US-GuyNeural",
           "en-US-JennyNeural", "en-US-AriaNeural", "en-US-DavisNeural", "en-GB-RyanNeural", "en-GB-SoniaNeural"),
}

# ---- 时限（秒）：AI 写词 + 配音最多 AI_BUDGET_S（各自 8 s / 10 s 封顶），超了就退回经典版。
# 这段时间不占播报的 voice.DEADLINE_S：台词和声音都好了以后，播报（错峰、连网关、进频道、念完）才开始计 DEADLINE_S（QA M2）。
TEXT_TIMEOUT_S = 8.0
TTS_TIMEOUT_S = 10.0
VOICES_TIMEOUT_S = 8.0
AI_BUDGET_S = TEXT_TIMEOUT_S + TTS_TIMEOUT_S
MAX_BYTES = 8 << 20                          # 响应最多读这么多（20 秒 24 kHz 单声道 WAV 约 1 MB）

# ---- 每日上限
USAGE_FILE = "ai_usage.json"
DEFAULT_CAP = 30
CAP_MAX = 200
PREVIEW_CAP = 20
KEEP_DAYS = 7

# ---- 费用估算（只用来给设置页显示"约 ¥x.xx（估算）"；按高峰价算，偏保守）
USD_PER_M_IN = 0.30
USD_PER_M_OUT = 1.20
USD_PER_M_CHARS = 15.0
CNY_PER_USD = 7.2

ERRORS = ("no_key", "bad_key", "bad_region", "quota", "timeout", "net", "cap", "bad_output")
KEY_RE = re.compile(r"^[\x21-\x7e]{8,300}$")
REGION_RE = re.compile(r"^[a-z0-9]{2,40}$")
VOICE_RE = re.compile(r"^[A-Za-z]{2,3}-[A-Za-z0-9]{2,8}-[A-Za-z0-9:\-]{2,80}$")


class AIError(Exception):
    """code = 给设置页的短代码（ERRORS）；detail = 记在 last 里的细节（text_http_401 / tts_timeout …）。"""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(detail or code)
        self.code = code if code in ERRORS else "net"
        self.detail = detail or self.code


def mask(key) -> str:
    """日志里提到 key 时只露最后 2 位。"""
    s = str(key or "")
    return "(none)" if not s else "***" + s[-2:] if len(s) > 8 else "***"


# ---------------------------------------------------------------- 设置
def settings(g: dict) -> dict:
    g = g or {}
    mode = g.get("voice_engine_mode") if g.get("voice_engine_mode") in MODES else "classic"
    try:
        cap = max(0, min(CAP_MAX, int(g.get("ai_daily_cap", DEFAULT_CAP))))
    except (TypeError, ValueError):
        cap = DEFAULT_CAP
    ds = str(g.get("ai_deepseek_key") or "").strip()
    az = str(g.get("ai_azure_key") or "").strip()
    region = re.sub(r"\s+", "", str(g.get("ai_azure_region") or "")).lower()
    voice = str(g.get("ai_azure_voice") or "").strip()
    model = str(g.get("ai_deepseek_model") or "").strip() or DEEPSEEK_MODEL
    return {"mode": mode, "ds_key": ds if KEY_RE.match(ds) else "", "az_key": az if KEY_RE.match(az) else "",
            "region": region if REGION_RE.match(region) else "", "voice": voice if VOICE_RE.match(voice) else "",
            "cap": cap, "model": model, "v2": _flag(g.get("ai_voice_v2"), V2_DEFAULT), "v2_langs": v2_langs(g.get("ai_voice_v2_langs")),
            "profanity": _flag(g.get("ai_voice_profanity"), True)}


# AI 语音 v2 总开关（设计页 §14）：设置 `ai_voice_v2`（桌面端隐藏设置，只在 config.toml 里；云端 env AI_VOICE_V2 经 cloudbot 传进来），
# 默认开。关掉 = v1 原样：v1 提示词（一段纯文本、约 10 秒）、v1 全部校验、AI 稿上限 20 秒、播放时限固定 40 秒。
V2_DEFAULT = True


def _flag(v, default: bool) -> bool:
    if v is None or (isinstance(v, str) and not v.strip()):
        return default
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in ("1", "true", "yes", "on")


# 【01-02 PM】v2 按语言开：设置 `ai_voice_v2_langs`（云端 env AI_VOICE_V2_LANGS），默认 "zh,en"。英文单独过不了线时设成 "zh"：
# 英文局走 v1（v1 提示词、校验、20 秒上限、固定 40 秒播放时限），中文照常 v2。总开关 ai_voice_v2 关了两种语言都是 v1。
V2_LANGS_DEFAULT = ("zh", "en")


def v2_langs(v) -> tuple:
    """"zh,en" / "zh" / ["en"] → ("zh", "en") 里的子集（顺序固定）；没写、写空或一个都认不出 → 默认两种都开。"""
    if v is None:
        return V2_LANGS_DEFAULT
    xs = v if isinstance(v, (list, tuple, set)) else re.split(r"[\s,;|/]+", str(v))
    got = {str(x).strip().lower() for x in xs if str(x).strip()}
    out = tuple(lg for lg in ("zh", "en") if lg in got)
    return out or V2_LANGS_DEFAULT


def v2_on(s: dict, lang: str | None = None) -> bool:
    """v2 开没开；给了 lang 就再看这种语言在不在 v2_langs 里。"""
    if not bool((s or {}).get("v2", V2_DEFAULT)):
        return False
    if lang is None:
        return True
    return ("zh" if lang == "zh" else "en") in tuple((s or {}).get("v2_langs") or V2_LANGS_DEFAULT)


def budget_s(s: dict) -> float:
    """写词 + 配音一共最多多久（v2：写词阶段 13 + 配音 10；v1：8 + 10）。"""
    from . import ai_voice2 as V2
    return V2.AI_BUDGET_S if v2_on(s) else AI_BUDGET_S


def max_s_of(script) -> float:
    """这份台词念出来最长多少秒：v2 的 AI 稿 = AI_MAX_S（40）；其余（v1 AI 稿、经典版）= VS.MAX_S（20）。"""
    from . import ai_voice2 as V2
    return V2.AI_MAX_S if (script or {}).get("v2") else VS.MAX_S


def text_ready(s: dict) -> bool:
    return bool(s.get("ds_key"))


def tts_ready(s: dict) -> bool:
    return bool(s.get("az_key") and s.get("region"))


_WL_CANON = {v.lower(): v for vs in VOICE_WHITELIST.values() for v in vs}


def canon_voice(voice_id: str) -> str:
    """白名单里的写法（大小写不敏感：en-us-andrewneural → en-US-AndrewNeural）；不在白名单 → ""。"""
    return _WL_CANON.get(str(voice_id or "").strip().lower(), "")


def allowed_voice(voice_id: str) -> bool:
    """在不在声音白名单里（哪门语言都算，大小写不敏感）。"""
    return bool(canon_voice(voice_id))


def voice_for(s: dict, lang: str) -> str:
    """Azure 声音：设置里选的（和台词同一语言、而且在白名单里）→ 否则这门语言的默认声音。"""
    lg = "zh" if str(lang).startswith("zh") else "en"
    v = canon_voice(s.get("voice") or "")
    if v and v in VOICE_WHITELIST[lg]:
        return v
    return DEFAULT_VOICES[lg]


def voice_replaced(s: dict) -> bool:
    """存档里选了白名单外的声音（会按默认声音念）：设置页那一行提示一句。"""
    v = s.get("voice") or ""
    return bool(v) and not allowed_voice(v)


# ---------------------------------------------------------------- HTTP（标准库；测试替换 `transport`）
def _urllib_transport(method: str, url: str, headers: dict, body: bytes | None, timeout: float) -> tuple:
    """→ (HTTP 状态码, 响应体)。HTTP 错误也返回状态码；连不上 / 超时抛 OSError 一类的异常。"""
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as e:
        try:
            data = e.read(4096)
        except Exception:
            data = b""
        return e.code, data


transport = _urllib_transport


def _left(deadline: float | None, cap: float) -> float:
    if deadline is None:
        return cap
    return min(cap, deadline - time.monotonic())


def _call(side: str, method: str, url: str, headers: dict, body: bytes | None, timeout: float) -> tuple:
    """side = text / tts / voices。网络层的异常 → AIError。"""
    if timeout <= 0.2:
        raise AIError("timeout", f"{side}_deadline")
    try:
        status, data = transport(method, url, headers, body, timeout)
    except AIError:
        raise
    except (socket.timeout, TimeoutError):
        raise AIError("timeout", f"{side}_timeout") from None
    except urllib.error.URLError as e:
        r = getattr(e, "reason", None)
        if isinstance(r, (socket.timeout, TimeoutError)):
            raise AIError("timeout", f"{side}_timeout") from None
        if isinstance(r, socket.gaierror) and side != "text":
            raise AIError("bad_region", f"{side}_dns") from None         # 区域写错 → 域名解析不到
        raise AIError("net", f"{side}_net") from None
    except (OSError, ValueError, http.client.HTTPException):        # IncompleteRead / BadStatusLine 不是 OSError（QA M1）
        raise AIError("net", f"{side}_net") from None
    if len(data or b"") > MAX_BYTES:
        raise AIError("bad_output", f"{side}_too_large")
    return int(status), data or b""


def _http_error(side: str, status: int) -> AIError:
    if status in (401, 403):
        return AIError("bad_key", f"{side}_http_{status}")
    if status in (402, 429):                                           # DeepSeek 402 = 余额不足；429 = 限流 / 配额
        return AIError("quota", f"{side}_http_{status}")
    if status == 404 and side != "text":
        return AIError("bad_region", f"{side}_http_404")
    if status == 400:
        return AIError("bad_output", f"{side}_http_400")
    return AIError("net", f"{side}_http_{status}")


# ---------------------------------------------------------------- DeepSeek
def deepseek_chat(s: dict, system: str, user: str, deadline: float | None = None, max_tokens: int = MAX_TOKENS,
                  temperature: float = TEMPERATURE, json_mode: bool = False, timeout_cap: float = TEXT_TIMEOUT_S) -> dict:
    """一次对话补全 → {"text", "tok_in", "tok_out", "cut"}；cut = 写到 max_tokens 被截断了（finish_reason == "length"）。
    max_tokens / temperature：赛后短评（`ai_comments`）一次写全队，用自己的值。
    json_mode = DeepSeek 的 JSON 输出（response_format json_object；提示词里要有"JSON"字样和格式示例）。偶尔会回空内容，调用方自己兜底。"""
    if not text_ready(s):
        raise AIError("no_key", "text_no_key")
    body = {"model": s.get("model") or DEEPSEEK_MODEL, "messages": [{"role": "system", "content": system},
                                                                    {"role": "user", "content": user}],
            "max_tokens": int(max_tokens), "temperature": float(temperature), "stream": False, **DEEPSEEK_THINKING_OFF}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    headers = {"Authorization": "Bearer " + s["ds_key"], "Content-Type": "application/json", "Accept": "application/json",
               "User-Agent": UA}
    status, data = _call("text", "POST", DEEPSEEK_URL, headers, json.dumps(body, ensure_ascii=False).encode("utf-8"),
                         _left(deadline, timeout_cap))
    if status != 200:
        log.info("AI 语音：DeepSeek 返回 %s（key %s）", status, mask(s["ds_key"]))
        raise _http_error("text", status)
    try:
        d = json.loads(data.decode("utf-8"))
        ch = d["choices"][0]
        text = str(ch["message"]["content"] or "")
        u = d.get("usage") or {}
        return {"text": text, "tok_in": int(u.get("prompt_tokens") or 0), "tok_out": int(u.get("completion_tokens") or 0),
                "cut": ch.get("finish_reason") == "length"}
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        raise AIError("bad_output", "text_bad_json") from None


# ---------------------------------------------------------------- Azure
def _azure_headers(s: dict) -> dict:
    return {"Ocp-Apim-Subscription-Key": s["az_key"], "User-Agent": UA}


def _ssml_body(text: str, rate: str = "") -> str:
    """<voice> 里面的那段（转义过的文字，加速时外面包一层 prosody）：Azure 按它计费（见 `billable_chars`）。"""
    body = html.escape(str(text or ""), quote=False)
    return f"<prosody rate='{rate}'>{body}</prosody>" if rate else body


def ssml(text: str, voice: str, rate: str = "") -> str:
    loc = "-".join(voice.split("-")[:2]) or "zh-CN"
    body = _ssml_body(text, rate)
    return (f"<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='{loc}'>"
            f"<voice name='{html.escape(voice)}'>{body}</voice></speak>")


def azure_tts(s: dict, text: str, voice: str, deadline: float | None = None, rate: str = "") -> bytes:
    """→ WAV 字节。"""
    if not tts_ready(s):
        raise AIError("no_key", "tts_no_key")
    headers = {**_azure_headers(s), "Content-Type": "application/ssml+xml", "X-Microsoft-OutputFormat": AZURE_FORMAT}
    status, data = _call("tts", "POST", AZURE_TTS_URL.format(region=s["region"]), headers,
                         ssml(text, voice, rate).encode("utf-8"), _left(deadline, TTS_TIMEOUT_S))
    if status != 200:
        log.info("AI 语音：Azure 合成返回 %s（区域 %s，key %s）", status, s["region"], mask(s["az_key"]))
        raise _http_error("tts", status)
    try:
        with wave.open(io.BytesIO(data)) as w:
            if w.getnframes() <= 0 or w.getsampwidth() != 2:
                raise ValueError("empty")
    except (wave.Error, EOFError, ValueError):
        raise AIError("bad_output", "tts_bad_audio") from None
    return data


def azure_voices(s: dict, deadline: float | None = None) -> list:
    """Azure 声音列表（只留中文 / 英文）→ [{id, name, lang, gender}]。"""
    if not tts_ready(s):
        raise AIError("no_key", "voices_no_key")
    status, data = _call("voices", "GET", AZURE_VOICES_URL.format(region=s["region"]), _azure_headers(s), None,
                         _left(deadline, VOICES_TIMEOUT_S))
    if status != 200:
        log.info("AI 语音：Azure 声音列表返回 %s（区域 %s，key %s）", status, s["region"], mask(s["az_key"]))
        raise _http_error("voices", status)
    try:
        rows = json.loads(data.decode("utf-8"))
        out = []
        for r in rows if isinstance(rows, list) else []:
            sid, loc = str(r.get("ShortName") or ""), str(r.get("Locale") or "")
            if not VOICE_RE.match(sid) or tts.lang_group(loc) not in ("zh", "en") or canon_voice(sid) != sid:
                continue
            out.append({"id": sid, "name": str(r.get("LocalName") or r.get("DisplayName") or sid), "lang": loc,
                        "gender": str(r.get("Gender") or "")})
    except (ValueError, AttributeError):
        raise AIError("bad_output", "voices_bad_json") from None
    order = {v: i for i, v in enumerate(VOICE_WHITELIST["zh"] + VOICE_WHITELIST["en"])}       # 白名单里的先后：默认、备选在前
    out.sort(key=lambda v: (order.get(v["id"], 99), v["id"]))
    return out


# ---------------------------------------------------------------- 每日用量
def _today() -> str:
    return time.strftime("%Y-%m-%d", time.localtime())


_LOCKS: dict = {}
_SHARED: dict = {}
_GUARD = threading.RLock()


def _key(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def _path_lock(path: str) -> threading.Lock:
    """同一个用量文件在整个进程里只有一把锁（几个 Usage 对象、设置页的 view() 副本都用它；QA M3）。"""
    with _GUARD:
        return _LOCKS.setdefault(_key(path), threading.Lock())


def shared_usage(path: str) -> "Usage":
    """同一个文件 → 同一个 Usage 对象（VoiceCast 和它的 view() 副本共用）。"""
    with _GUARD:
        u = _SHARED.get(_key(path))
        if u is None:
            u = _SHARED[_key(path)] = Usage(path)
        return u


class Usage:
    """{"days": {"YYYY-MM-DD": {"games", "preview", "tok_in", "tok_out", "chars", "reports"}}}（chars = Azure 计费字符，汉字 × 2，见 `billable_chars`），按本机日期，最多留 KEEP_DAYS 天。
    kind：game = 一局 AI 语音；report = 一局 AI 战报短评（`ai_comments`，各记各的字段）；preview = 试听 / 测试。
    game 和 report **共用一个每日上限**（`ai_daily_cap`：两者加起来不超过它）；preview 另有 PREVIEW_CAP。
    today 可注入（测试换日）。读写失败都不影响播报：读不到当 0，写不了只记日志。
    读 → 改 → 写都在这个文件的进程级锁里；"查上限 + 记一局"是一步（`try_reserve`）。"""
    FIELDS = ("games", "preview", "tok_in", "tok_out", "chars", "reports")
    KINDS = {"game": "games", "report": "reports", "preview": "preview"}

    def __init__(self, path: str, today=None):
        self.path = path
        self.today = today or _today
        self.lock = _path_lock(path)

    def _load(self) -> dict:
        try:
            d = json.loads(atomic.read_text(self.path))
        except (OSError, ValueError):
            return {"days": {}}
        days = d.get("days") if isinstance(d, dict) else None
        return {"days": days if isinstance(days, dict) else {}}

    @classmethod
    def _row(cls, data: dict, key: str) -> dict:
        """一天的那一行；坏掉的字段（"x"、列表、整行不是 dict）都当 0（QA m4）。"""
        row = data["days"].get(key)
        row = row if isinstance(row, dict) else {}
        out = {}
        for k in cls.FIELDS:
            try:
                out[k] = max(0, int(row.get(k) or 0))
            except (TypeError, ValueError):
                out[k] = 0
        return out

    def _save(self, data: dict) -> None:
        for old in sorted(data["days"])[:-KEEP_DAYS]:
            data["days"].pop(old, None)
        atomic.write_text(self.path, json.dumps(data, ensure_ascii=False, separators=(",", ":")))

    def day(self) -> dict:
        return self._row(self._load(), self.today())

    @classmethod
    def _field(cls, kind: str) -> str:
        return cls.KINDS.get(kind, "preview")

    @staticmethod
    def _ok(row: dict, kind: str, cap: int) -> bool:
        if kind in ("game", "report"):                   # 语音和战报短评共用一个上限
            return cap <= 0 or row["games"] + row["reports"] < cap
        return row["preview"] < PREVIEW_CAP

    @staticmethod
    def used(row: dict) -> int:
        """今天算进每日上限的局数（语音 + 战报短评）。"""
        return int(row.get("games", 0) or 0) + int(row.get("reports", 0) or 0)

    def allowed(self, kind: str, cap: int) -> bool:
        return self._ok(self.day(), kind, cap)

    def try_reserve(self, kind: str, cap: int) -> str | None:
        """查上限并先记上这一局（一步，在锁里）。→ 记在哪一天（给 `release`）；到上限 → None。"""
        with self.lock:
            data = self._load()
            key = self.today()
            row = self._row(data, key)
            if not self._ok(row, kind, cap):
                return None
            row[self._field(kind)] += 1
            data["days"][key] = row
            self._save(data)
            return key

    def release(self, kind: str, key: str) -> None:
        """撤回 `try_reserve` 记的那一局（没花钱，或者没播出去）。"""
        with self.lock:
            data = self._load()
            if key not in data["days"]:
                return
            row = self._row(data, key)
            f = self._field(kind)
            row[f] = max(0, row[f] - 1)
            data["days"][key] = row
            self._save(data)

    def add(self, kind: str = "", **n) -> None:
        """kind = game / report / preview → 这一类的局数 +1；n = tok_in / tok_out / chars 累加。"""
        with self.lock:
            data = self._load()
            key = self.today()
            row = self._row(data, key)
            if kind in self.KINDS:
                row[self._field(kind)] += 1
            for k in ("tok_in", "tok_out", "chars"):
                try:
                    row[k] += max(0, int(n.get(k) or 0))
                except (TypeError, ValueError):
                    pass
            data["days"][key] = row
            self._save(data)


def est_cny(day: dict) -> float:
    usd = (day.get("tok_in", 0) * USD_PER_M_IN + day.get("tok_out", 0) * USD_PER_M_OUT
           + day.get("chars", 0) * USD_PER_M_CHARS) / 1e6
    return round(usd * CNY_PER_USD, 2)


# ---------------------------------------------------------------- 提示词（文案：开黑语音里的损友 / LPL 解说 / 虎扑 / B 站 / 抗压背锅吧）
# AI 腔：模型最爱写、玩家一看就知道是 AI 的套话。提示词里点名不许用，输出检查里见到就不要（AI 短评 / AI 语音共用这一份）。
AI_ESE_ZH = (
    # 前 BAN_SHOWN["zh"] 个会写进提示词（最典型的）；后面的只在输出检查里拦。结构问题（三明治、一个模子）靠写法对照（contrast）和句式禁令
    "展现了", "令人印象深刻", "可圈可点", "出色", "表现亮眼", "高光时刻", "再接再厉", "加油", "辛苦了", "建议", "总的来说", "功不可没",
    "不可或缺", "值得一提", "继续加油", "相信下次", "堪称", "发挥稳定", "稳定发挥", "彰显", "诠释", "大放异彩", "淋漓尽致", "游刃有余",
    "无可挑剔", "当之无愧", "实至名归", "中流砥柱", "关键作用", "为团队", "下次加油", "别灰心", "虽败犹荣", "别往心里去",
    "展现出", "展示了", "印象深刻", "值得肯定", "值得称赞", "出色发挥", "精彩的表现", "精彩表现", "熠熠生辉", "恰到好处",
    "有目共睹", "不负众望", "毋庸置疑", "无疑是", "可谓", "坚实的后盾", "发挥了重要", "至关重要", "重要贡献", "做出了贡献",
    "团队的胜利", "继续努力", "希望下次", "期待你", "不要灰心", "仍需努力", "还需努力", "有待提高", "提升空间", "胜败乃兵家常事",
    "总而言之", "综上", "让我们", "开个玩笑", "开玩笑的", "名不虚传",
    "表现不错", "高光表现", "拿到手软", "不容小觑", "全力以赴", "不得不说",
    # 「尽力了」故意不加：句子池里的「队友尽力了，你尽兴了」用到了它；「亮眼」「高光」单独不加：池子里有「不亮眼」「没高光」这种反着用的
    # 辛苦了 / 加油 / 建议 / 拿到手软：池子里有几句反着用（测试里的 POOL_IRONIC），模型写这几个词基本是正经套话，照拦
)
AI_ESE_EN = (
    "showcased", "impressive", "amazing", "incredible", "masterclass", "keep it up", "solid game", "well played", "great job",
    "unsung hero",
    "solid performance", "MVP-worthy", "stellar", "outstanding", "excellent", "remarkable", "commendable", "testament to",
    "instrumental", "played a key role", "truly", "overall", "room for improvement", "keep your head up", "better luck next",
    "no offense", "showcase", "showcasing", "keep up the", "solid showing", "kudos", "good job", "nice work", "great work", "pivotal",
    "key role", "valuable", "contribution", "at the end of the day", "it's worth noting", "notably", "don't give up",
    "chin up", "next time you'll", "you'll get them", "there's always next", "just kidding", "all in good fun", "but hey",
    "let's break", "fantastic", "phenomenal", "props to", "shoutout",
)
BAN_SHOWN = {"zh": 12, "en": 10}             # 提示词里只点名最典型的（全写进去太长，还会把词"提醒"给模型）；输出检查用全表
# "虽然……但是……" / "尽管……还是……"：先夸后损（或先损后找补）的三明治句式
_AI_ESE_ZH_RE = re.compile(r"虽然[^。！？!?]{0,16}(但|可是|不过|却)|尽管[^。！？!?]{0,16}(但|仍|还是|却)")
_AI_ESE_EN_RE = re.compile(r"(?<![A-Za-z])(" + "|".join(re.escape(w).replace(r"\ ", r"\s+").replace(r"\-", r"[\s-]?")
                                                     for w in sorted(AI_ESE_EN, key=len, reverse=True)) + r")(?![A-Za-z])", re.I)
# 夸 / 毒舌档的转折（「X挺好，就是Y」「X，可惜Y」/ "X, but Y"）：三明治的变体，躲得过上面的正则；轻损档本来允许轻微转折，不查
_TURN_ZH_RE = re.compile(r"[，,]\s*(就是|但|不过|可惜|只是)")
_TURN_EN_RE = re.compile(r"\b(but|though)\b", re.I)
# 不管哪一档都不许的「先夸后损」：X挺好，就是Y / Fine game, but Y（轻损也不行：评审点名最 AI 的一句就是这个）
_PRAISE_TURN_ZH_RE = re.compile(r"(挺好|不错|还行|可以|挺稳|挺猛)[^，,。]{0,4}[，,]\s*(就是|但|不过|可惜|只是)")
_PRAISE_TURN_EN_RE = re.compile(r"\b(good|fine|nice|solid|decent|great)\b[^.!?]{0,24}[,.]\s*(but|though)\b", re.I)
_PUNCT_RE = re.compile(r"[\W_]+", re.U)
# 英文句尾补一个单词评语（"... Rough." / "Cute." / "Bold call."）：GPT 的口头禅
_TAG_EN_RE = re.compile(r"[.!?,:]\s*(Rough|Cute|Spotless|Unlucky|Respect|Wild|Bold call|Brutal|Clean|Yikes|Oof|Legend|Iconic)[.!]?\s*$", re.I)


def _champ_log(why: str, text: str, lg: str, game) -> None:
    """外来英雄拦下时记一行（PM 12-30：查 George 那局的真实原因）：只记英雄代号和名表版本，不记台词、玩家名、puuid。"""
    if why != "foreign_champ" or game is None:
        return
    try:
        from . import ai_champs
        log.info("AI 台词提到阵容外的英雄：%s（%s；本局 %d 个英雄；名表 %s），这句不用", ai_champs.foreign(text, lg, game.champs, game.names),
                 lg, len(game.champs), ai_champs.version())
    except Exception:
        log.debug("记外来英雄出错", exc_info=True)


def _champ_ok_log(text: str, lg: str, game) -> None:
    """通过检查的台词也记一行英雄核对（PM 12-30）：提到了哪些英雄（代号），阵容认没认出来。不记台词、玩家名、puuid。"""
    try:
        from . import ai_champs
        said = sorted(ai_champs.mentioned(text, lg))
        log.info("AI 台词英雄核对：提到 %s；本局阵容%s（名表 %s）", ", ".join(said) or "无",
                 f"认出 {len(game.champs)} 个" if game is not None and game.champs else "认不全，没查", ai_champs.version())
    except Exception:
        log.debug("记英雄核对出错", exc_info=True)


def ai_ese(text, allow=()) -> str:
    """这段话里的 AI 腔套话（第一个命中的）；没有 → ""。中英文都查（中文句子里夹英文也算）。
    allow = 这局卡片上真有的称号（Unsung Hero 等）：念称号名是念事实，先抹掉再查（reviewer 12-29）。"""
    s = str(text or "")
    for t in allow or ():
        if t:
            s = re.sub(re.escape(t), " ", s, flags=re.I)
    for w in AI_ESE_ZH:
        if w in s:
            return w
    m = _AI_ESE_ZH_RE.search(s) or _AI_ESE_EN_RE.search(s)
    return m.group(0) if m else ""


def bad_shape(text, lang: str, tone: str = "") -> str:
    """一句短评的句式问题 → 原因；没有 → ""。夸 / 毒舌不许转折（三明治）；哪一档都不许「X挺好，就是Y」；英文不许句尾补一个单词评语。"""
    s = str(text or "").strip()
    if tone in ("praise", "roast") and (_TURN_ZH_RE.search(s) if lang == "zh" else _TURN_EN_RE.search(s)):
        return "sandwich"
    if (_PRAISE_TURN_ZH_RE if lang == "zh" else _PRAISE_TURN_EN_RE).search(s):
        return "sandwich"
    if lang == "en" and _TAG_EN_RE.search(s):
        return "tag_word"
    return ""


# 语气参考：全部原样取自句子池（commentary_pool.json / team_roast.json，测试会核对），学味道不照抄。
# (语气, 模式, 中文, 英文)；模式 any = 都能给，sr / aram / arena = 只在那个模式的提示词里出现。
STYLE = (
    ("praise", "any", "对面赛后大概在查你战绩。", "They're checking your profile now."),
    ("praise", "any", "谁露头谁没，输出稳。", "Anyone who peeked got deleted."),
    ("praise", "any", "队友敢上，是因为你在后面。", "They went in because you had them."),
    ("praise", "any", "滑得很，对面抓了个寂寞。", "Slippery. They grabbed at air."),
    ("praise", "any", "队友沉得比你拉得快。", "They sank faster than you pulled."),
    ("praise", "aram", "这条桥今天归你管。", "You owned the bridge today."),
    ("praise", "arena", "海克斯选得对，人也打得对。", "Right augments, right plays."),
    ("tease", "any", "神仙打架，你是最凡的神仙。", "Among gods, the most mortal one."),
    ("tease", "any", "各项数据都很谦虚。", "Humble numbers across the board."),
    ("tease", "any", "上分车坐得舒服吗？", "Comfy ride on the win bus?"),
    ("roast", "any", "对面看见你就像看见钱。", "They looked at you and saw gold."),
    ("roast", "any", "人体描边大师。", "Hit everything except the target."),
    ("roast", "any", "队友尽力了，你尽兴了。", "They tried hard. You had fun."),
    ("roast", "any", "先手把自己开没了。", "Engaged. Deleted yourself."),
    ("roast", "any", "查无此人。", "Player not found."),
    ("roast", "sr", "对面打野抓你抓出了感情。", "Their jungler misses you already."),
    ("roast", "aram", "冲得比小兵还快，倒得也快。", "Beat the minions in. Died as fast."),
    ("roast", "arena", "队友负责打，你负责鼓掌。", "They did the fighting. You clapped."),
    ("team", "any", "比烂大赛，全员进决赛。", "Race to the bottom. Everyone won."),
    ("team", "any", "你们是来打架还是来上供的。", "Here to fight, or to pay tribute?"),
)
TONE_NAME = {"zh": {"praise": "夸", "tease": "轻损", "roast": "毒舌", "team": "全队"},
             "en": {"praise": "praise", "tease": "tease", "roast": "roast", "team": "whole team"}}


# 提示词里每种语气给几句（这个模式专用的排前面）。有了写法对照（contrast），语气参考只留几句定味道，省 token
STYLE_SHOWN = {"praise": 3, "tease": 2, "roast": 3, "team": 1}


def style_examples(profile: str, lang: str, tones=("praise", "tease", "roast"), per: dict | None = None) -> list:
    """这个模式能给的语气参考 → [(语气, 中文, 英文)]（按 tones 的顺序）。per = 每种语气最多几句（这个模式专用的优先）。"""
    out = []
    for tone in tones:
        rows = [(t, zh, en) for (t, m, zh, en) in STYLE if t == tone and m == profile] + \
               [(t, zh, en) for (t, m, zh, en) in STYLE if t == tone and m == "any"]
        out += rows[:per[tone]] if per and tone in per else rows
    return out


def ugly(p) -> bool:
    """击杀 / 死亡 / 助攻难看：死得比参与的还多，或者死了一堆、头没几个（0/8/9、2/7/8；拿命换头的 7/9/7 不算）。"""
    k, d, a = (int(getattr(p, x, 0) or 0) for x in ("kills", "deaths", "assists"))
    return d >= max(3, k + a) or (d >= 5 and d >= 2 * k + 3)


def tone_of(rep, p) -> str:
    """这个人在 AI 文案里的语气：排在前面 → 夸；排在后面但打得不差（或者斗魂小队名次在前一半）→ 轻损；真打得差 → 毒舌。
    输了、排在前面但击杀 / 死亡 / 助攻难看（`ugly`）→ 轻损：不硬夸。"""
    meta = ((rep.comments or {}).get("meta") or {}).get(p.key) or {}
    if meta.get("band") != "bottom":
        return "tease" if not getattr(rep, "win", False) and ugly(p) else "praise"
    return "roast" if VS.poor(rep, p) else "tease"


PERSONA = {
    "zh": "你是这帮人开黑语音里那个嘴最碎的损友，懂游戏，说话是 LPL 解说的骚话、虎扑步行街的锐评、B 站弹幕、抗压背锅吧老哥的混合味儿。",
    "en": "You're the trash-talking friend in the team's Discord voice call: knows the game, dry and deadpan, "
          "talks like a League caster crossed with r/leagueoflegends and Twitch chat.",
}
TONE_GUIDE = {
    "zh": ("   - 夸：挑他这局最硬的一件事（数据、称号、英雄外号都行），说得像队友真服了：可以直接服（“没他这局打不了”）、"
           "可以夸张（“对面赛后在查你战绩”）、可以拿英雄身份玩反差（辅助拿一堆头 → 谁才是C）。不吹成神，不堆形容词，整句只有服，不转折。\n"
           "   - 轻损：没到真拉，但也没什么好夸：被队友盖住了，或者数据平平、难看。拿他的数据开涮，像朋友顺嘴一句（躺赢、蹭车、气氛组、梦游），"
           "带笑，不扎心，不安慰，也不硬夸。\n"
           "   - 毒舌：这把是真拉。只损，不夸，不找补；损的是他的数据和这局的事实，要有画面：比喻（提款机、送温暖、单机版）、"
           "反话（今天算你有良心）、阴阳怪气（奶的是对面吧）。比称号再狠一步，别只是把称号换个说法。\n"),
    "en": ("   - praise: pick the one hardest fact from this game and react like a friend who's genuinely impressed: blunt respect, "
           "exaggeration, or a role-reversal joke (support with the most kills). No hype adjectives, respect only, no 'but'.\n"
           "   - tease: not terrible, nothing to brag about either: someone stole the spotlight, or the numbers are flat or ugly. "
           "Rib them about the numbers: passenger, along for the ride, background character. A grin, no sting, no comfort, no forced praise.\n"
           "   - roast: they were genuinely bad. Roast only, no compliment, no softening; roast the numbers and facts. Make it visual: ATM, "
           "free delivery, single-player mode, sarcasm. Go one step harsher than the title; don't just reword it.\n"),
}
VOICE_RULES = {
    "zh": ("像人说话：口语、短句；梗最多一个，而且要贴着这局的数据，贴不上就不用。少用成语和四字词，不写对仗、排比，不用感叹号。"
           "不讲道理、不说教、不鼓励、不安慰、不展望下一把。\n"
           "   句子长相要换着来，别每句都是「英雄外号＋数据，＋评语」：有的用数据起句，有的用一个画面起句，有的直接下结论；英雄外号不一定放句首。\n"
           "   这几种一律不写：先夸后损、先损后找补（X挺好，就是Y／X，但Y／虽然……但是……／X，可惜Y）；用「这把」起句；「建议……」「要是……就好了」；"
           "连着两句都用问号；句尾单独补一个评价词（干净。稳。可惜。）；拉满、打满、拿到手软这种什么都能套的词。\n"
           "   称号、强项、短板是素材，别原样念，也别把下面的词一字不改地套上去：存活 → 命硬、抓不到；发育 → 肥、富；承伤 → 扛、肉；"
           "控制 → 按住、控到死；支援 → 跑断腿；输出 → 手热、伤害爆。\n"
           "   黑话用在对的地方，没合适的就别硬用：白给（死得毫无价值）、送温暖或提款机（一直被杀）、梦游（人在心不在）、下饭（菜得好笑）、"
           "挂机（几乎没参与）、带飞（一个人带赢）、躺赢（没出力也赢了）、C（核心输出位）、抗压（顶着劣势不崩）、稳如老狗（基本不死）。\n"
           "   英雄外号只用你有把握的（锤石叫锤哥、盲僧叫瞎子、亚索叫快乐风男这一类），没把握就用中文名；不说这局哪个技能中没中。\n"
           "   不许出现 AI 腔，比如：{ban}。\n"),
    "en": ("Sound like a person: short, casual, contractions; at most one meme, and only if it fits this game's numbers. "
           "No hype adjectives, no lessons, no encouragement, no comfort, no 'next game'.\n"
           "   Vary the shape: don't make every line 'Champion + stat: verdict'. Open with the number, an image, or the verdict; "
           "the champion doesn't have to come first.\n"
           "   Never: compliment sandwiches ('X, but Y', 'fine game, just…'); a one-word reaction tacked on the end ('Rough.', 'Cute.', "
           "'Spotless.', 'Bold call.'); 'Champion: phrase.' colon lines more than once; two questions in a row; 'you should…'.\n"
           "   Title, strengths and weak spot are raw material, not lines to recite. Say it like a player: hard to kill, fed, ate the damage, "
           "locked them down, ran everywhere, hot hands. Don't copy these words verbatim either.\n"
           "   Slang where it fits, never forced: int / inting, gapped, diff (support diff), carried, along for the ride, AFK-adjacent, "
           "free gold, unkillable.\n"
           "   Champion nicknames only if you're sure; don't claim a specific skill hit or missed.\n"
           "   No AI-sounding phrases, e.g. {ban}.\n"),
}
# 写法对照（短评专用）：数据 → 成句，坏句和好句并排。三种模式通用（没有峡谷词、不写人数）。
# 两组轮换（按局号固定，相邻局错开）：只有一套、每局都发，中档模型会把 ✓ 里最显眼的词当成每局的口头禅。
# 左边的数据只写成说法（"辅助拿了一堆击杀"），不写具体的击杀 / 死亡 / 助攻：数据刚好对上时模型会整句照搬。
_CONTRAST_HEAD = "写法对照（✗ 是 AI 腔，✓ 是要的味道；学怎么从数据想到这句，✓ 的原词一个也别用）：\n"
_CONTRAST_SETS = (
    ("夸｜辅助拿了一堆击杀 ✗ 锤石表现出色，击杀数亮眼。 ✓ 辅助十个头，C位在旁边看戏。 / Support with ten kills. Who's carrying who?\n"
     "轻损｜赢了，零杀零死 ✗ 打得挺好，就是队友更强。 ✓ 零杀零死，躺得挺平。 / Zero kills, zero deaths. Comfy seat.\n"
     "毒舌｜死得最多 ✗ 死亡有点多，建议注意走位。 ✓ 八次白给，奶的是对面吧。 / Eight deaths. Healing the other team?\n"),
    ("夸｜一次没死 ✗ 全场零死亡，生存能力很强。 ✓ 对面敲了一整局，没敲开。 / They swung all game. Nothing.\n"
     "夸｜助攻多、几乎不拿头 ✗ 助攻拿到手软，团队意识出色。 ✓ 人头全让了，菩萨。 / All assists, zero greed.\n"
     "轻损｜输了，零杀死得多 ✗ 虽然零杀，但承伤也很重要。 ✓ 存在感全靠黑白画面。 / Mostly grey screen.\n"
     "毒舌｜零助攻 ✗ 参与度较低，需要多配合。 ✓ 单机版玩得挺开心。 / Single-player mode.\n"),
)
_CONTRAST_TAIL = ("全队 ✗ 大家都辛苦了，下次加油！ ✓ 锅太多，一人领一口。 / Blame buffet. Everyone ate.\n"
                  "整批别一个模子：✗ 石头人零死，干净。／瞎子就死一次，稳。／日女十个助攻，舒服。\n")
CONTRAST_ALL = "".join(_CONTRAST_SETS) + _CONTRAST_TAIL      # copied() 查这个：两组都算


def _pick(seed, n: int) -> int:
    """按局号挑第几套示范（同一局固定，相邻局错开；不用 hash()：每次启动会变）。"""
    return zlib.crc32(str(seed if seed is not None else "").encode("utf-8")) % n


def contrast(seed) -> str:
    """这一局给哪一组写法对照（按局号固定）。不含花括号。"""
    return _CONTRAST_HEAD + _CONTRAST_SETS[_pick(seed, len(_CONTRAST_SETS))] + _CONTRAST_TAIL


_GOOD_RE = re.compile(r"✓ ([^/／✗✓]+?)。? / ([^\n]+)")
_CLAUSE_RE = re.compile(r"[，,。.!！?？；;：:]+")
_NUM_ZH_RE = re.compile(r"[零一二两三四五六七八九十百几\d]")
_STAT_ZH_RE = re.compile(r"[零一二两三四五六七八九十百几\d个次杀死头助攻倒]")
_WORD_EN_RE = re.compile(r"[a-z']+(?:-[a-z']+)*")
# 中文关键短语：至少 KEY_ZH 个字，而且去掉数字和数据词（个、次、杀、死、头、助攻）还剩 KEY_ZH_REST 个字。
# 「八次白给」「零杀零死」「辅助十个头」「锅太多」不算：黑话 / 数据本身谁都会这么说，拦了等于不许用黑话
KEY_ZH, KEY_ZH_REST = 4, 3
KEY_EN = 3                     # 英文关键短语：至少这么多个词（"Comfy seat"、"Single-player mode" 是普通说法，不算）


def _keys_zh(line: str) -> list:
    out = [_norm(c) for c in _CLAUSE_RE.split(line)]
    return [_NUM_ZH_RE.sub("", k) for k in out if len(k) >= KEY_ZH and len(_STAT_ZH_RE.sub("", k)) >= KEY_ZH_REST]


def _keys_en(line: str) -> list:
    out = [" ".join(_WORD_EN_RE.findall(c.lower())) for c in _CLAUSE_RE.split(line)]
    whole = " ".join(_WORD_EN_RE.findall(line.lower()))
    return [k for k in out + [whole] if len(k.split()) >= KEY_EN]


_COPY_KEYS = None


def _copy_keys() -> tuple:
    global _COPY_KEYS
    if _COPY_KEYS is None:
        zh, en = set(), set()
        for m in _GOOD_RE.finditer(CONTRAST_ALL):
            zh.update(_keys_zh(m.group(1)))
            en.update(_keys_en(m.group(2)))
        _COPY_KEYS = (tuple(sorted(zh)), tuple(sorted(en)))
    return _COPY_KEYS


def copied(zh: str, en: str) -> bool:
    """搬了写法对照（两组都查，不管这局给的是哪组）里 ✓ 的关键短语 → 这句不要。
    不只拦整句：好句按标点拆成短语，任何一个够长的短语原样出现就算（「锤哥十个头，C位在旁边看戏」只换了主语，照样拦）。
    中文去掉数字再比（换个数也算照搬）；太短、或者只是数据 + 黑话的短语不算（「八次白给」「零杀零死」：谁都能这么说）；
    英文按词比，不到 KEY_EN 个词的短语不算。"""
    kz, ke = _copy_keys()
    a = _NUM_ZH_RE.sub("", _norm(zh))
    b = " " + " ".join(_WORD_EN_RE.findall(str(en or "").lower())) + " "
    return any(k in a for k in kz) or any(f" {k} " in b for k in ke)


# AI 语音：一段好的样子（两套轮换，按局号固定）和点名册的样子（只学节奏和串法）。
# 示范里不放固定的口头禅（散会、某某的某某）；英文示范拿英雄名起句的不超过 2 句，不然是在教模型写出会被 rollcall 拦下的东西
FLOW_EXAMPLE = {
    "zh": (
        "一段好的样子（只学节奏和串法；人数、名字、内容按这局来，示范里的词一个也别用）：\n"
        "输得不冤。星妈奶了一整局，奶不过对面；洛每次先冲进去，回头一看没人。烬伤害打了，人头全归别人。"
        "最离谱的是劫，零助攻，单机版。石头人死了十次，碎成沙了。\n",
        "一段好的样子（只学节奏和串法；人数、名字、内容按这局来，示范里的词一个也别用）：\n"
        "这局没悬念。瑟提就倒一次；薇恩跟在后面捡人头。十五个助攻全是娜美唱出来的。亚索一次没送，像借了别人的号；"
        "至于牛头，零杀，一块路障。这车太稳，没人想下。\n",
    ),
    "en": (
        "What good sounds like (copy the flow only; player count, names and content come from this game; don't reuse its words):\n"
        "We earned this one. Soraka healed all game and still lost the race, while Rakan dove, turned around, nobody home. "
        "Jhin did the damage; somebody else took the kills. And Zed? Zero assists. Ten deaths on Malphite. He's gravel.\n",
        "What good sounds like (copy the flow only; player count, names and content come from this game; don't reuse its words):\n"
        "Easy one, and Sett's fists did most of it: one death. Vayne trailed, picking up kills. "
        "Fifteen assists, all Nami. Yasuo didn't int; check the account. And Alistar, zero kills, a speed bump. "
        "Nobody's getting off this bus.\n",
    ),
}
FLOW_BAD = {
    "zh": "不要的样子（点名册）：输了。老王的索拉卡奶不住。小鱼的洛没人跟。大饼的烬零杀。豆豆的劫单机。阿杰的墨菲特碎了。\n",
    "en": "What bad sounds like (roll call): We lost. AOD on Soraka healed. Rakan went in. Jhin had zero kills. Zed had zero assists. "
          "Malphite died.\n",
}
# 示范里每个人的称呼（测试用：示范自己不能过不了点名册检查）
FLOW_NAMES = {
    "zh": (("星妈", "索拉卡", "洛", "烬", "劫", "石头人", "墨菲特"), ("瑟提", "薇恩", "娜美", "亚索", "牛头", "阿利斯塔")),
    "en": (("Soraka", "Rakan", "Jhin", "Zed", "Malphite"), ("Sett", "Vayne", "Nami", "Yasuo", "Alistar")),
}


_FLOW_KEYS: dict = {}


def _flow_keys(lg: str) -> tuple:
    """两套语音示范（只要正文，不要开头那行说明）拆出来的关键短语；和短评的照抄检查同一套拆法。"""
    if lg not in _FLOW_KEYS:
        ks = set()
        for ex in FLOW_EXAMPLE[lg]:
            body = ex.split("\n", 1)[1] if "\n" in ex else ex
            ks.update(_keys_zh(body) if lg == "zh" else _keys_en(body)[:-1] if _keys_en(body) else ())
        # 带英雄称呼的短语不算（「石头人死了次」「星妈奶了整局」：这局正好有这个英雄就会误伤正常的稿子）
        names = {str(x).lower() for grp in FLOW_NAMES[lg] for x in grp}
        _FLOW_KEYS[lg] = tuple(sorted(k for k in ks if k and not any(nm in k for nm in names)))
    return _FLOW_KEYS[lg]


def flow_copied(text: str, lang: str) -> int:
    """语音稿里原样搬了几段示范里的关键短语（两套都查）。搬了两段以上 → 不要（text_copied）；一段算撞车，放过。"""
    lg = "zh" if lang == "zh" else "en"
    if lg == "zh":
        a = _NUM_ZH_RE.sub("", _norm(text))
        return sum(1 for k in _flow_keys(lg) if k in a)
    b = " " + " ".join(_WORD_EN_RE.findall(str(text or "").lower())) + " "
    return sum(1 for k in _flow_keys(lg) if f" {k} " in b)


def flow(lang: str, seed) -> str:
    """这一局的语音示范：好的一段（按局号挑一套）+ 点名册的反例。"""
    lg = "zh" if lang == "zh" else "en"
    return FLOW_EXAMPLE[lg][_pick(seed, len(FLOW_EXAMPLE[lg]))] + FLOW_BAD[lg]


def _ban_text(lang: str) -> str:
    return "、".join(AI_ESE_ZH[:BAN_SHOWN["zh"]]) if lang == "zh" else ", ".join(AI_ESE_EN[:BAN_SHOWN["en"]])


def _style_text(profile: str, lang: str, tones=("praise", "tease", "roast"), both: bool = False) -> str:
    """语气参考那几行。both = 中文提示词里中英一起给（AI 短评两种语言都要写）。"""
    rows = style_examples(profile, lang, tones, STYLE_SHOWN)
    if lang == "zh":
        return "\n".join(f"{TONE_NAME['zh'][t]}：{zh}" + (f" / {en}" if both else "") for t, zh, en in rows)
    return "\n".join(f"{TONE_NAME['en'][t]}: {en}" for t, _zh, en in rows)


SYSTEM = {
    "zh": ("{persona}\n"
           "这局刚打完，你在语音里给我们这一队来一段赛后点评，会直接用语音念出来。\n"
           "规则：\n"
           "1. 只输出要念的台词本身：一段纯文本，不要标题、列表、引号、括号注释、表情符号。\n"
           "2. 全长不超过 {chars} 个汉字（大约 {sec} 秒能念完）。最狠的那句（包袱）放在前半段；最后一句只能是可有可无的补一刀，"
           "念不完时会从句末截掉，截掉也不能丢重点。\n"
           "3. 你是一个解说一口气点评这局，不是点名：开头一句给整局定性（别只说“赢了”“输了”），中间把每个人都带到，"
           "最后一句收住，最好是个包袱（把前面的梗拐回来，或者一句定性；不总结，不鼓励）。"
           "每个人至少提到一次，按给出的先后顺序；称呼用名字，或者只说英雄、英雄外号，听得出是谁就行，别每次都“某某的某某”。"
           "可以两个人放一句里对比，可以用“另一边”“至于”“最离谱的是”这类转场。"
           "字数很紧：夸的人一笔带过，最好笑的那个多给几个字；超了字数，排在后面的人会被整句截掉。"
           "「卡片」是战报上已经写着的那句，别原样念，换个角度接着说。\n"
           "4. 按每个人的「语气」说：\n{tone_guide}"
           "5. {voice_rules}"
           "6. 如果写了全队都打得差，加一句冲着全队的吐槽，可以当收尾。\n"
           "7. 不许脏话、不许骂人，不碰现实身份（地域、民族、性别、外貌、家人等）；损的是这局的操作，不是这个人。\n"
           "8. 除了击杀、死亡、助攻，不念任何数字；不说名次、第几，不解释先后是怎么排的。\n"
           "9. 只说给出的信息里有的事，不编这局没发生的细节（比如哪一波团、哪个技能空了）。{mode_rule}\n"
           "{flow}"
           "语气参考（学这个味道，别照抄）：\n{examples}"),
    "en": ("{persona}\n"
           "The game just ended. Give our team a quick post-game rundown in voice chat; it will be read out loud.\n"
           "Rules:\n"
           "1. Output only the lines to be spoken: one paragraph of plain English text. No headings, lists, quotes, "
           "stage directions, emoji or Chinese characters.\n"
           "2. At most {words} words (about {sec} seconds). Put the hardest-hitting line in the first half; the last sentence must be "
           "an optional extra jab, because an overrun gets cut from the end and the joke must survive the cut.\n"
           "3. You're one caster calling the game in a single breath, not reading a roll call. Open with one line that sums up the game "
           "(not just 'we won' / 'we lost'), bring every player in, in the order given, and close with a punchline "
           "(a callback to an earlier joke, or a verdict; no summary, no encouragement). "
           "Each player needs one mention: their name, or just the champion or its nickname, as long as it's clear who; "
           "don't say '<name> on <champ>' every time. "
           "Pair two players in one sentence, use transitions ('meanwhile', 'and then there's'). "
           "Words are tight: praise gets a quick nod, the funniest player gets the extra words; go over and the last players get cut off. "
           "'card' is the line already printed on the report: don't read it out, riff on it.\n"
           "4. Match each player's tone:\n{tone_guide}"
           "5. {voice_rules}"
           "6. If the whole team played badly, add one jab at the whole team; it can be the closer.\n"
           "7. Keep it clean: no profanity, no slurs, nothing about real-world identity (race, gender, looks, family, where they're from). "
           "Roast the play, not the person.\n"
           "8. Apart from kills, deaths and assists, say no numbers or placements, and never explain how the order was decided.\n"
           "9. Only use facts given below; don't invent moments (a specific fight, a missed skill).{mode_rule}\n"
           "{flow}"
           "Tone references (copy the flavour, not the lines):\n{examples}"),
}
RIFT_WORDS = {"zh": "对线、打野、补刀、兵线、视野、插眼、小龙、大龙、先锋、塔、野区、峡谷",
              "en": "lane, laning, jungle, gank, CS, farm, vision, ward, dragon, drake, baron, herald, tower, turret, Rift"}
MODE_RULE = {
    "zh": {"sr": "",
           "aram": "\n10. 这是大乱斗：就一条桥、从头打到尾。不要用峡谷才有的词（" + RIFT_WORDS["zh"] + "）；可以用桥、桥头、复活读秒这类大乱斗的说法。",
           "arena": "\n10. 这是斗魂竞技场：一轮一轮小队对打。不要用峡谷才有的词（" + RIFT_WORDS["zh"] + "）；可以用轮次、海克斯、出局这类说法；"
                    "也不要说几个人（两个人、三人、双人之类）。"},
    "en": {"sr": "",
           "aram": "\n10. This is ARAM: one bridge, nonstop fighting. No Rift-only words (" + RIFT_WORDS["en"] + "); "
                   "bridge, respawn timer and the like are fine.",
           "arena": "\n10. This is Arena: squads fight round by round. No Rift-only words (" + RIFT_WORDS["en"] + "); "
                    "rounds, augments, getting knocked out are fine. Never state how many players there are (duo, two, three…)."},
}
MODE_NAME = {"zh": {"sr": "召唤师峡谷", "aram": "大乱斗", "arena": "斗魂竞技场"}, "en": {"sr": "Summoner's Rift", "aram": "ARAM",
                                                                                 "arena": "Arena"}}


def _profile(rep) -> str:
    from . import commentary as C
    p = C._profile(rep)
    return p if p in ("sr", "aram", "arena") else "sr"


def _strengths(p, dims: tuple, lang: str) -> tuple:
    """这个人自己最突出的 2 个维度 / 最弱的 1 个 → 维度名（不带任何数值）。"""
    from . import score8
    six = getattr(p, "six", None) or {}
    vals = [(float(six.get(k) or 0), k) for k in dims if k in six]
    if len(vals) < 3:
        return [], ""
    vals.sort(key=lambda x: (-x[0], x[1]))
    names = score8.NAMES["zh" if lang == "zh" else "en"]
    return [names[k] for _v, k in vals[:2]], names[vals[-1][1]]


def facts(rep, lang: str) -> list:
    """我们这一队（显示顺序）每个人能公开说的东西。call = 念得出来的名字（念不出来 → 英雄名）：
    不再给"某某的某某"，一个人光称呼就占掉六到九个字，模型只能每人补一个短语，念出来就是点名册。"""
    from . import postgame as P, score8
    lg = "zh" if lang == "zh" else "en"
    prof = _profile(rep)
    dims = getattr(score8.PROFILES.get(prof), "dims", score8.DIMS)
    out = []
    for p in P.squad(rep):
        if getattr(p, "afk", False) or getattr(p, "bot", False):
            continue
        champ = VS.champ_spoken(getattr(p, "champion", ""), lg, getattr(p, "champion_id", 0) or 0)
        good, weak = _strengths(p, dims, lg)
        t = VS._title(rep, p, lg)
        c = str(((rep.comments or {}).get(lg) or {}).get(p.key) or "").strip()
        call = VS.speakable(getattr(p, "name", ""), champ, lg) or champ or ("这位队友" if lg == "zh" else "a teammate")
        out.append({"call": call, "champ": champ, "kda": f"{p.kills}/{p.deaths}/{p.assists}", "tone": tone_of(rep, p),
                    "k": int(p.kills or 0), "d": int(p.deaths or 0), "a": int(p.assists or 0),
                    "title": "" if VS.has_score_words(t) else t, "good": good, "weak": weak,
                    "line": "" if VS.has_score_words(c) else c, "mvp": bool(getattr(p, "mvp", False))})
    return out


def budget_chars(lang: str, budget_s: float) -> int:
    """时长预算 → 字数（中文按 4.5 字 / 秒；英文按 2.7 词 / 秒），留一点标点停顿的余量。"""
    return int(budget_s * (VS.ZH_CPS if lang == "zh" else VS.EN_WPS) * 0.85)


PROMPT_TARGET_RATIO = 0.5           # 约 10 秒（PM 12-29：第 8 次真跑被截 24%，11 秒时第 9 次还有 14%，模型平均仍写到 15.5 秒）


def prompt(rep, lang: str, budget_s: float = VS.TARGET_S, recent: list | None = None) -> tuple:
    """→ (system, user)。只带战报本来就公开的东西；不带分数、权重、基线。"""
    lg = "zh" if lang == "zh" else "en"
    prof = _profile(rep)
    target_s = min(budget_s, VS.MAX_S * PROMPT_TARGET_RATIO)   # 让模型自己写短（预算的三分之二），念不完在句末截的情况少触发（PM 12-29）
    n = budget_chars(lg, target_s)
    rows = facts(rep, lg)
    team_line = str((rep.team_comment or {}).get(lg) or "").strip() if not rep.win else ""
    if VS.has_score_words(team_line):
        team_line = ""
    all_bad = bool(team_line)                          # 输了而且全队都打得差：战报结果旁边那一句（roast.assign_team）就有
    tones = ("praise", "tease", "roast") + (("team",) if all_bad else ())
    system = SYSTEM[lg].format(persona=PERSONA[lg], chars=n, words=n, sec=int(target_s), tone_guide=TONE_GUIDE[lg],
                               voice_rules=VOICE_RULES[lg].format(ban=_ban_text(lg)), mode_rule=MODE_RULE[lg][prof],
                               flow=flow(lg, getattr(rep, "game_id", "")), examples=_style_text(prof, lg, tones))
    place = VS._place_text(rep, lg) if prof == "arena" else ""
    if lg == "zh":
        lines = [f"模式：{MODE_NAME[lg][prof]}", f"结果：{'赢了' if rep.win else '输了'}" + (f"（小队第 {place}）" if place else ""),
                 f"我们这一队 {len(rows)} 人，按表现从好到差："]
        for i, r in enumerate(rows, 1):
            bits = ([f"名字：{r['call']}"] if r["call"] != r["champ"] else []) + (
                [f"英雄：{r['champ']}"] if r["champ"] else []) + [f"语气：{TONE_NAME['zh'][r['tone']]}", f"击杀/死亡/助攻：{r['kda']}"]
            if r["mvp"]:
                bits.append("本局最佳")
            if r["title"]:
                bits.append(f"称号：{r['title']}")
            if r["good"]:
                bits.append("强项：" + "、".join(r["good"]))
            if r["weak"]:
                bits.append("短板：" + r["weak"])
            if r["line"]:
                bits.append(f"卡片：{r['line']}")
            lines.append(f"{i}. " + "；".join(bits))
        if all_bad:
            lines.append("全队都打得差" + (f"（战报里的全队一句：{team_line}）" if team_line else ""))
        if recent:
            lines.append("最近几局用过的开头，别重复：" + " / ".join(recent))
        lines.append("写这局的赛后语音台词：一个解说一口气说下来，不是点名。")
    else:
        lines = [f"Mode: {MODE_NAME[lg][prof]}", f"Result: {'win' if rep.win else 'loss'}" + (f" (squad finished {place})" if place else ""),
                 f"Our team, {len(rows)} players, best to worst:"]
        for i, r in enumerate(rows, 1):
            bits = ([f"name: {r['call']}"] if r["call"] != r["champ"] else []) + (
                [f"champion: {r['champ']}"] if r["champ"] else []) + [f"tone: {TONE_NAME['en'][r['tone']]}", f"kills/deaths/assists: {r['kda']}"]
            if r["mvp"]:
                bits.append("MVP")
            if r["title"]:
                bits.append(f"title: {r['title']}")
            if r["good"]:
                bits.append("strengths: " + ", ".join(r["good"]))
            if r["weak"]:
                bits.append("weak spot: " + r["weak"])
            if r["line"]:
                bits.append(f"card: {r['line']}")
            lines.append(f"{i}. " + "; ".join(bits))
        if all_bad:
            lines.append("The whole team played badly" + (f" (report's team line: {team_line})" if team_line else ""))
        if recent:
            lines.append("Openings used in recent games, do not repeat: " + " / ".join(recent))
        lines.append("Write this game's post-game voice lines: one caster in one breath, not a roll call.")
    return system, "\n".join(lines)


TEST_PROMPT = {"zh": ("你是英雄联盟赛后语音解说。只输出一句不超过 30 个字的纯文本。", "用一句俏皮话告诉大家：AI 语音已经接通了。"),
               "en": ("You are a League of Legends post-game voice caster. Output one plain sentence of at most 15 words.",
                      "Tell everyone, playfully, that the AI voice is connected.")}


# ---------------------------------------------------------------- 输出检查
_MD_RE = re.compile(r"(^#|\n#|^\s*[-*•]\s|\n\s*[-*•]\s|^\s*\d+[.)、]\s|\n\s*\d+[.)、]\s|\[[^\]]*\]\(|<[^>]+>|\|)")
_EMPH_RE = re.compile(r"\*\*|__|`")                  # 加粗 / 代码标记：去掉就能念（QA m6）；列表、标题、链接才整段不要
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b-\u200f\u2060\ufeff]")   # 控制字符会让 SSML 不合法（QA m3）；零宽字符念不出来还会躲过检查
# 兜底的敏感词（提示词里已经不许；模型还是写了 → 这段不要，QA m5）：和 AI 短评共用 `ai_blocklist`
_BLOCK_ZH = ai_blocklist.ZH
_BLOCK_EN = ai_blocklist.EN
_CJK_RE = re.compile(r"[㐀-鿿豈-﫿]")
_SENT_RE = {"zh": re.compile(r"[^。！？!?…]+[。！？!?…]+[”’]?"), "en": re.compile(r"[^.!?]+[.!?]+[\"']?")}


ROLLCALL_SHARE = 0.8                                  # 这么多句子都是拿某个人的名字 / 英雄起句 → 点名册
ROLLCALL_MIN = 4


def _norm(s: str) -> str:
    return _PUNCT_RE.sub("", str(s or "")).lower()


def parrot(text, card=()) -> int:
    """台词里原样念了几句卡片上的短评（去掉标点、大小写比；太短的不算）。"""
    t = _norm(text)
    return sum(1 for c in card if len(_norm(c)) >= 5 and _norm(c) in t)


def _fit(s: str, lg: str, budget_s: float, rx) -> str:
    """从头取完整的句子（或小句），念得完的最长那段。"""
    out = ""
    for m in rx.finditer(s):
        x = m.group(0).strip()
        nxt = (out + ("" if lg == "zh" else " ") + x).strip() if out else x
        if VS.estimate(nxt, lg) > budget_s:
            break
        out = nxt
    return out


def rollcall(text, lang: str, names=()) -> bool:
    """点名册：至少 ROLLCALL_MIN 句，而且 ROLLCALL_SHARE 以上的句子拿某个人的名字或英雄起句（"某某的某某……。"一句接一句）。"""
    lg = "zh" if lang == "zh" else "en"
    sents = [m.group(0).strip() for m in _SENT_RE[lg].finditer(str(text or ""))]
    keys = [k.lower() for k in names if k and len(k) >= (1 if lg == "zh" else 2)]
    if len(sents) < ROLLCALL_MIN or not keys:
        return False
    hit = sum(1 for x in sents if any(x.lower().startswith(k) for k in keys))
    return hit >= ROLLCALL_SHARE * len(sents)


def stat_players(rows: list) -> list:
    """`facts()` 的每一行 → 数字核对用的 `ai_numbers.Player`（名字 + 英雄 + 击杀 / 死亡 / 助攻）。"""
    return [ai_numbers.player((r.get("call"), r.get("champ")), r.get("k"), r.get("d"), r.get("a")) for r in rows]


def clean(text, lang: str, budget_s: float = VS.MAX_S, profile: str = "", cut: bool = False, card=(), names=(),
          stats=None, game=None, titles=()) -> str:
    """模型的输出 → 能念的台词；不合格抛 AIError("bad_output")：
    纯文本（不许列表 / 标题 / 链接 / 标签；加粗记号去掉）、去掉 emoji 和控制字符、语言对得上、不碰评分类的词、没有 AI 腔（`ai_ese`）、
    合这个模式的规矩（profile = sr / aram / arena，和句子池同一套 `mode_ok`）、念得完（超了在句末截，截不出来就不要）。
    card = 卡片上每个人那句短评：原样念了两句以上 → 不要（text_parrot）；names = 每个人的名字 / 英雄：点名册 → 不要（text_rollcall）。
    cut = 模型写到一半被截断：只留完整的句子。
    stats = 这局每个人的 `ai_numbers.Player`：念到的击杀 / 死亡 / 助攻对不上数据 → 不要（text_numbers）；None = 不核对（测试接通那一句）。
    game = 这局的 `ai_facts.Game`：说我们没有英雄、把「未知」当英雄念、整局输赢说反 → 不要（text_facts）；None = 不查。"""
    from . import commentary as C
    lg = "zh" if lang == "zh" else "en"
    s = _CTRL_RE.sub("", str(text or "")).strip()
    if _MD_RE.search(s):
        raise AIError("bad_output", "text_markdown")
    s = _EMPH_RE.sub("", s)
    s = C.scrub(s)                                     # 换行 → 空格、去 emoji / 链接 / @
    s = s.strip().strip("\"'“”‘’「」").strip()
    if s and cut:
        s = "".join(m.group(0) for m in _SENT_RE[lg].finditer(s)).strip() if lg == "zh" else \
            " ".join(m.group(0).strip() for m in _SENT_RE[lg].finditer(s))
    if not s:
        raise AIError("bad_output", "text_empty")
    if VS.has_score_words(s):
        raise AIError("bad_output", "text_score_words")
    if ai_blocklist.hit(s, names):
        raise AIError("bad_output", "text_tone")
    if stats is not None and ai_numbers.check(s, lg, stats, invented=ai_numbers.INVENTED_BLOCKS):
        raise AIError("bad_output", "text_numbers")
    why = ai_facts.contradicts(s, lg, game)
    if why:
        _champ_log(why, s, lg, game)
        raise AIError("bad_output", "text_champ" if why == "foreign_champ" else "text_facts")
    if ai_ese(s, titles):
        raise AIError("bad_output", "text_ai_ese")
    if parrot(s, card) >= 2:
        raise AIError("bad_output", "text_parrot")
    if rollcall(s, lg, names):
        raise AIError("bad_output", "text_rollcall")
    if flow_copied(s, lg) >= 2:
        raise AIError("bad_output", "text_copied")
    if profile and not VS.mode_ok({"zh": s, "en": s, "mode": "any"}, profile):
        raise AIError("bad_output", "text_mode")
    cjk = len(_CJK_RE.findall(s))
    if lg == "en" and cjk:
        raise AIError("bad_output", "text_lang")
    if lg == "zh" and cjk < 4:
        raise AIError("bad_output", "text_lang")
    if VS.estimate(VS._ensure_end(s, lg), lg) <= budget_s:
        return VS._ensure_end(s, lg)
    out = _fit(s, lg, budget_s, _SENT_RE[lg])
    if not out or VS.estimate(out, lg) < VS.MIN_S * 0.5:
        raise AIError("bad_output", "text_too_long")
    return out


def opener(text: str) -> str:
    """台词的开头（记进历史，下几局让模型别重复）。"""
    m = re.match(r"[^。！？!?.,，]{2,24}", str(text or ""))
    return m.group(0).strip() if m else str(text or "")[:16]


# ---------------------------------------------------------------- 组装
HIST_KEY = VS.HIST + "ai"


def ai_script(rep, lang: str, s: dict, budget_s: float = VS.TARGET_S, deadline: float | None = None, on_tokens=None) -> dict:
    """DeepSeek 写这一局的台词 → 和 `voice_script.build` 同形的 dict（多一个 "ai": True）。失败抛 AIError。
    on_tokens(tok_in, tok_out)：拿到回复就调（计用量；之后的检查不合格也已经花了钱）。"""
    from . import commentary as C
    lg = "zh" if lang == "zh" else "en"
    skip = VS.eligible(rep)
    if skip:
        return {"lang": lg, "text": "", "parts": [], "est": 0.0, "ids": {}, "skip": skip, "ai": True}
    recent = [x for x in C.recent_ids(rep.game_id, HIST_KEY, rep) if isinstance(x, str)][-5:]
    if v2_on(s, lg):                                   # v2（设计页 ai-voice-v2）：按人分行 JSON、逐人核对；AI_VOICE_V2_LANGS 没开这种语言 → v1
        from . import ai_voice2 as V2
        return V2.script(rep, lg, s, deadline, on_tokens=on_tokens, recent=recent)
    system, user = prompt(rep, lg, budget_s, recent)
    r = deepseek_chat(s, system, user, deadline)
    if on_tokens is not None:
        on_tokens(r["tok_in"], r["tok_out"])
    rows = facts(rep, lg)
    game = ai_facts.of(rep, _profile(rep))
    text = clean(r["text"], lg, VS.MAX_S, profile=_profile(rep), cut=r.get("cut", False), card=[x["line"] for x in rows],
                 names=[x["call"] for x in rows] + [x["champ"] for x in rows], stats=stat_players(rows),
                 game=game, titles=[x["title"] for x in rows])
    _champ_ok_log(text, lg, game)
    from . import ai_judge                             # 词表拦不住委婉说法：再请 DeepSeek 判一次（失败 / 超时放行，词表兜底）
    if ai_judge.blocks(ai_judge.judge(text, lg, s, deadline, on_tokens=on_tokens)):
        raise AIError("bad_output", "text_judge")
    return {"lang": lg, "text": text, "parts": [("ai", text)], "est": round(VS.estimate(text, lg), 2),
            "ids": {HIST_KEY: opener(text)}, "skip": "", "ai": True}


def ai_test_text(lang: str, s: dict, deadline: float | None = None, on_tokens=None) -> str:
    lg = "zh" if lang == "zh" else "en"
    system, user = TEST_PROMPT[lg]
    r = deepseek_chat(s, system, user, deadline)
    if on_tokens is not None:
        on_tokens(r["tok_in"], r["tok_out"])
    return clean(r["text"], lg, VS.MAX_S, cut=r.get("cut", False))


# Azure 按「计费字符」收费：汉字（含日文汉字、韩文汉字）一个算 2 个，其余（字母、数字、标点、空格）一个算 1 个；
# SSML 里除了 <speak> 和 <voice> 标签，其余标记也计费：加速重念时的 <prosody rate='+20%'>…</prosody>、
# 转义出来的 &amp; / &lt; 都算（PM 01-01 复审）。所以按 `_ssml_body` 实际发出去的那段算，不按原文。
# 2027-01-01 前一律按 len(text) 记，中文台词少记了一半（PM 01-01 拆独立 PR 修）。
_BILL_2X_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0002fa1f]")


def billable_chars(text) -> int:
    """这段字符串 Azure 要收多少计费字符（汉字 × 2，其余 × 1）。"""
    t = str(text or "")
    return len(t) + len(_BILL_2X_RE.findall(t))


def billable_tts(text, rate: str = "") -> int:
    """念这段台词一次的计费字符：`<voice>` 里面实际发出去的那段（转义 + 加速时的 prosody 标签）。"""
    return billable_chars(_ssml_body(text, rate))


def ai_clip(text: str, lang: str, s: dict, volume: float = 1.0, deadline: float | None = None, on_chars=None,
            max_s: float = VS.MAX_S):
    """Azure 念 → tts.Clip（48 kHz 双声道）。念出来超过 max_s（经典版 / v1 = MAX_S 20；v2 的 AI 稿 = AI_MAX_S 40，见 `max_s_of`）
    → 语速加快再合成一次（最多 +40%）；还超 → AIError。"""
    vid = voice_for(s, lang)
    if not allowed_voice(vid):                      # voice_for 保证不会走到；改坏了宁可不念也不用白名单外的声音
        raise AIError("bad_output", "tts_voice_not_allowed")
    voice = tts.Voice(vid, vid, "-".join(vid.split("-")[:2]), "azure")
    wav = azure_tts(s, text, vid, deadline)
    if on_chars is not None:
        on_chars(billable_tts(text))
    pcm = tts.to_pcm48(wav, volume)
    clip = tts.Clip(pcm, max(0.0, tts.pcm_seconds(pcm) - tts.LEAD_S - tts.TAIL_S), voice, text)
    if clip.seconds > max_s:
        rate = f"+{min(40, int((clip.seconds / max_s - 1) * 100) + 8)}%"
        wav = azure_tts(s, text, vid, deadline, rate=rate)
        if on_chars is not None:
            on_chars(billable_tts(text, rate))
        pcm = tts.to_pcm48(wav, volume)
        clip = tts.Clip(pcm, max(0.0, tts.pcm_seconds(pcm) - tts.LEAD_S - tts.TAIL_S), voice, text)
        if clip.seconds > max_s + 1.0:
            raise AIError("bad_output", "tts_too_long")
    return clip


def usage_path() -> str:
    from . import config
    return os.path.join(config.app_dir(), USAGE_FILE)
