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

from . import atomic, tts, voice_script as VS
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
TEMPERATURE = 1.1

# ---- Azure 语音
AZURE_TTS_URL = "https://{region}.tts.speech.microsoft.com/cognitiveservices/v1"
AZURE_VOICES_URL = "https://{region}.tts.speech.microsoft.com/cognitiveservices/voices/list"
AZURE_FORMAT = "riff-24khz-16bit-mono-pcm"
DEFAULT_VOICES = {"zh": "zh-CN-YunxiNeural", "en": "en-US-AndrewNeural"}
ALT_VOICES = {"zh": "zh-CN-XiaoxiaoNeural", "en": "en-US-AvaNeural"}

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
            "cap": cap, "model": model}


def text_ready(s: dict) -> bool:
    return bool(s.get("ds_key"))


def tts_ready(s: dict) -> bool:
    return bool(s.get("az_key") and s.get("region"))


def voice_for(s: dict, lang: str) -> str:
    """Azure 声音：设置里选的（和台词同一语言）→ 否则这门语言的默认声音。"""
    lg = "zh" if str(lang).startswith("zh") else "en"
    v = s.get("voice") or ""
    if v and tts.lang_group(v[:5]) == lg:
        return v
    return DEFAULT_VOICES[lg]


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
                  temperature: float = TEMPERATURE) -> dict:
    """一次对话补全 → {"text", "tok_in", "tok_out", "cut"}；cut = 写到 max_tokens 被截断了（finish_reason == "length"）。
    max_tokens / temperature：赛后短评（`ai_comments`）一次写全队，用自己的值。"""
    if not text_ready(s):
        raise AIError("no_key", "text_no_key")
    body = {"model": s.get("model") or DEEPSEEK_MODEL, "messages": [{"role": "system", "content": system},
                                                                    {"role": "user", "content": user}],
            "max_tokens": int(max_tokens), "temperature": float(temperature), "stream": False, **DEEPSEEK_THINKING_OFF}
    headers = {"Authorization": "Bearer " + s["ds_key"], "Content-Type": "application/json", "Accept": "application/json",
               "User-Agent": UA}
    status, data = _call("text", "POST", DEEPSEEK_URL, headers, json.dumps(body, ensure_ascii=False).encode("utf-8"),
                         _left(deadline, TEXT_TIMEOUT_S))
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


def ssml(text: str, voice: str, rate: str = "") -> str:
    loc = "-".join(voice.split("-")[:2]) or "zh-CN"
    body = html.escape(text, quote=False)
    if rate:
        body = f"<prosody rate='{rate}'>{body}</prosody>"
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
            if not VOICE_RE.match(sid) or tts.lang_group(loc) not in ("zh", "en"):
                continue
            out.append({"id": sid, "name": str(r.get("LocalName") or r.get("DisplayName") or sid), "lang": loc,
                        "gender": str(r.get("Gender") or "")})
    except (ValueError, AttributeError):
        raise AIError("bad_output", "voices_bad_json") from None
    order = {DEFAULT_VOICES["zh"]: 0, ALT_VOICES["zh"]: 1, DEFAULT_VOICES["en"]: 2, ALT_VOICES["en"]: 3}
    out.sort(key=lambda v: (order.get(v["id"], 9), tts.lang_group(v["lang"]) != "zh", v["lang"], v["id"]))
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
    """{"days": {"YYYY-MM-DD": {"games", "preview", "tok_in", "tok_out", "chars", "reports"}}}，按本机日期，最多留 KEEP_DAYS 天。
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
    # 前 BAN_SHOWN["zh"] 个会写进提示词（最典型的）；后面的只在输出检查里拦
    "展现了", "令人印象深刻", "可圈可点", "不可或缺", "值得一提", "出色", "再接再厉", "继续加油", "相信下次",
    "总的来说", "堪称", "功不可没", "发挥稳定", "稳定发挥", "彰显", "诠释", "大放异彩", "淋漓尽致", "游刃有余", "无可挑剔",
    "当之无愧", "实至名归", "中流砥柱", "关键作用", "为团队", "下次加油", "别灰心", "虽败犹荣", "别往心里去",
    "展现出", "展示了", "印象深刻", "值得肯定", "值得称赞", "出色发挥", "精彩的表现", "精彩表现", "熠熠生辉", "恰到好处",
    "有目共睹", "不负众望", "毋庸置疑", "无疑是", "可谓", "坚实的后盾", "发挥了重要", "至关重要", "重要贡献", "做出了贡献",
    "团队的胜利", "继续努力", "希望下次", "期待你", "不要灰心", "仍需努力", "还需努力", "有待提高", "提升空间", "胜败乃兵家常事",
    "总而言之", "综上", "让我们", "开个玩笑", "开玩笑的", "名不虚传",
)
AI_ESE_EN = (
    "showcased", "impressive", "keep it up", "solid game", "solid performance", "MVP-worthy", "stellar", "outstanding",
    "excellent", "remarkable", "commendable", "well played", "great job", "testament to", "instrumental", "played a key role",
    "unsung hero", "truly", "overall", "room for improvement", "keep your head up", "better luck next", "no offense",
    "showcase", "showcasing", "keep up the", "solid showing", "kudos", "good job", "nice work", "great work", "pivotal",
    "key role", "valuable", "contribution", "at the end of the day", "it's worth noting", "notably", "don't give up",
    "chin up", "next time you'll", "you'll get them", "there's always next", "just kidding", "all in good fun", "but hey",
    "let's break",
)
BAN_SHOWN = {"zh": 29, "en": 23}             # 提示词里点名的个数（全写进去太长，还容易把词"提醒"给模型）
# "虽然……但是……" / "尽管……还是……"：先夸后损（或先损后找补）的三明治句式
_AI_ESE_ZH_RE = re.compile(r"虽然[^。！？!?]{0,16}(但|可是|不过|却)|尽管[^。！？!?]{0,16}(但|仍|还是|却)")
_AI_ESE_EN_RE = re.compile(r"(?<![A-Za-z])(" + "|".join(re.escape(w).replace(r"\ ", r"\s+").replace(r"\-", r"[\s-]?")
                                                     for w in sorted(AI_ESE_EN, key=len, reverse=True)) + r")(?![A-Za-z])", re.I)


def ai_ese(text) -> str:
    """这段话里的 AI 腔套话（第一个命中的）；没有 → ""。中英文都查（中文句子里夹英文也算）。"""
    s = str(text or "")
    for w in AI_ESE_ZH:
        if w in s:
            return w
    m = _AI_ESE_ZH_RE.search(s) or _AI_ESE_EN_RE.search(s)
    return m.group(0) if m else ""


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
    ("roast", "aram", "冲得比小兵还快，倒得也是。", "Beat the minions in. Died first."),
    ("roast", "arena", "队友负责打，你负责鼓掌。", "They did the fighting. You clapped."),
    ("team", "any", "比烂大赛，全员进决赛。", "Race to the bottom. Everyone won."),
    ("team", "any", "你们是来打架还是来上供的。", "Here to fight, or to pay tribute?"),
)
TONE_NAME = {"zh": {"praise": "夸", "tease": "轻损", "roast": "毒舌", "team": "全队"},
             "en": {"praise": "praise", "tease": "tease", "roast": "roast", "team": "whole team"}}


def style_examples(profile: str, lang: str, tones=("praise", "tease", "roast")) -> list:
    """这个模式能给的语气参考 → [(语气, 中文, 英文)]（按 tones 的顺序）。"""
    return [(t, zh, en) for tone in tones for (t, m, zh, en) in STYLE if t == tone and m in ("any", profile)]


def tone_of(rep, p) -> str:
    """这个人在 AI 文案里的语气：排在前面 → 夸；排在后面但打得不差（或者斗魂小队名次在前一半）→ 轻损；真打得差 → 毒舌。"""
    meta = ((rep.comments or {}).get("meta") or {}).get(p.key) or {}
    if meta.get("band") != "bottom":
        return "praise"
    return "roast" if VS.poor(rep, p) else "tease"


PERSONA = {
    "zh": "你是这帮人开黑语音里那个嘴最碎的损友，懂游戏，说话是 LPL 解说的骚话、虎扑步行街的锐评、B 站弹幕、抗压背锅吧老哥的混合味儿。",
    "en": "You're the trash-talking friend in the team's Discord voice call: knows the game, dry and deadpan, "
          "talks like a League caster crossed with r/leagueoflegends and Twitch chat.",
}
TONE_GUIDE = {
    "zh": ("   - 夸：抓住他这局一件具体的事夸（称号、强项、击杀/死亡/助攻、英雄的外号或招牌技能），像朋友真服了，一句到位，不吹成神。\n"
           "   - 轻损：他其实打得不差，只是排在后面。调侃一下，带笑，不扎心。\n"
           "   - 毒舌：这把是真拉。直接损，要有画面、好笑、一针见血（比喻、反话、阴阳怪气都行）；不先夸后损，结尾不找补、不安慰。\n"),
    "en": ("   - praise: pin it on one concrete thing from this game (title, strength, kills/deaths/assists, the champion's "
           "signature thing). A friend who's actually impressed, in one breath. No hype words.\n"
           "   - tease: they played fine, just ranked low. A light jab with a grin.\n"
           "   - roast: they were genuinely bad. Sharp, visual, funny, deadpan. No compliment first, no softening after.\n"),
}
VOICE_RULES = {
    "zh": ("像人说话：口语、短句，能省主语就省；梗点到为止，不硬凹；少用成语，不写排比，不连用感叹号。"
           "不讲道理、不说教、不鼓励、不展望下一把。\n"
           "   称号、强项、短板是素材，别原样念（别写“地图控制出色”“不愧是某某称号”），换成玩家的说法："
           "存活 → 命硬、滑；发育 → 钱多、肥；承伤 → 扛得住；控制 → 控得死；支援 → 哪都有你；输出 → 手热、伤害爆。"
           "英雄可以用外号和定位开玩笑（锤哥、瞎子、猫咪挂件），但不说这局哪个技能中没中。\n"
           "   不许出现 AI 腔，比如：{ban}；也不要“虽然……但是……”这种先夸后损的句式。\n"),
    "en": ("Sound like a person: short, casual, contractions; one meme at most, never explain the joke; no hype adjectives. "
           "No lessons, no moralising, no encouragement, no 'next game'.\n"
           "   Title, strengths and weak spot are raw material, not lines to recite (never 'great map control' or "
           "'lived up to the title'). Say it like a player: Survival → hard to kill, slippery; Economy → rich, fed; "
           "Tank → ate the damage; Control → locked them down; Support → always there; Damage → hot hands. "
           "Champion nicknames and identity jokes are fine; don't claim a specific skill hit or missed.\n"
           "   No AI-sounding phrases, e.g. {ban}. No 'X, but Y' compliment sandwiches.\n"),
}


def _ban_text(lang: str) -> str:
    return "、".join(AI_ESE_ZH[:BAN_SHOWN["zh"]]) if lang == "zh" else ", ".join(AI_ESE_EN[:BAN_SHOWN["en"]])


def _style_text(profile: str, lang: str, tones=("praise", "tease", "roast"), both: bool = False) -> str:
    """语气参考那几行。both = 中文提示词里中英一起给（AI 短评两种语言都要写）。"""
    rows = style_examples(profile, lang, tones)
    if lang == "zh":
        return "\n".join(f"{TONE_NAME['zh'][t]}：{zh}" + (f" / {en}" if both else "") for t, zh, en in rows)
    return "\n".join(f"{TONE_NAME['en'][t]}: {en}" for t, _zh, en in rows)


SYSTEM = {
    "zh": ("{persona}\n"
           "这局刚打完，你在语音里给我们这一队来一段赛后点评，会直接用语音念出来。\n"
           "规则：\n"
           "1. 只输出要念的台词本身：一段纯文本，不要标题、列表、引号、括号注释、表情符号。\n"
           "2. 全长不超过 {chars} 个汉字（大约 {sec} 秒能念完）。\n"
           "3. 按给出的先后顺序，把我们这一队的每个人都点到（用给出的称呼），排前面的先说。开头一句定调，最后一句收住，不总结陈词。"
           "字数很紧：每人就一句、十个字上下，点到就走；超了字数，排在后面的人会被整句截掉。\n"
           "4. 按每个人的「语气」说：\n{tone_guide}"
           "5. {voice_rules}"
           "6. 如果写了全队都打得差，加一句冲着全队的吐槽。\n"
           "7. 不许脏话、不许骂人，不碰现实身份（地域、民族、性别、外貌、家人等）；损的是这局的操作，不是这个人。\n"
           "8. 除了击杀、死亡、助攻，不念任何数字；不说名次、第几，不解释先后是怎么排的。\n"
           "9. 只说给出的信息里有的事，不编这局没发生的细节（比如哪一波团、哪个技能空了）。{mode_rule}\n"
           "语气参考（学这个味道，别照抄）：\n{examples}"),
    "en": ("{persona}\n"
           "The game just ended. Give our team a quick post-game rundown in voice chat; it will be read out loud.\n"
           "Rules:\n"
           "1. Output only the lines to be spoken: one paragraph of plain English text. No headings, lists, quotes, "
           "stage directions, emoji or Chinese characters.\n"
           "2. At most {words} words (about {sec} seconds).\n"
           "3. Mention every player on our team, in the order given, using the given call names. "
           "Open with one line that sets the mood, close with one line. No wrap-up summary. "
           "Words are tight: one short line per player, about six words; go over and the last players get cut off.\n"
           "4. Match each player's tone:\n{tone_guide}"
           "5. {voice_rules}"
           "6. If the whole team played badly, add one jab at the whole team.\n"
           "7. Keep it clean: no profanity, no slurs, nothing about real-world identity (race, gender, looks, family, where they're from). "
           "Roast the play, not the person.\n"
           "8. Apart from kills, deaths and assists, say no numbers or placements, and never explain how the order was decided.\n"
           "9. Only use facts given below; don't invent moments (a specific fight, a missed skill).{mode_rule}\n"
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
    """我们这一队（显示顺序）每个人能公开说的东西。"""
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
        out.append({"call": VS.who(p, lg), "champ": champ, "kda": f"{p.kills}/{p.deaths}/{p.assists}", "tone": tone_of(rep, p),
                    "title": "" if VS.has_score_words(t) else t, "good": good, "weak": weak,
                    "line": "" if VS.has_score_words(c) else c, "mvp": bool(getattr(p, "mvp", False))})
    return out


def budget_chars(lang: str, budget_s: float) -> int:
    """时长预算 → 字数（中文按 4.5 字 / 秒；英文按 2.7 词 / 秒），留一点标点停顿的余量。"""
    return int(budget_s * (VS.ZH_CPS if lang == "zh" else VS.EN_WPS) * 0.85)


def prompt(rep, lang: str, budget_s: float = VS.TARGET_S, recent: list | None = None) -> tuple:
    """→ (system, user)。只带战报本来就公开的东西；不带分数、权重、基线。"""
    lg = "zh" if lang == "zh" else "en"
    prof = _profile(rep)
    n = budget_chars(lg, budget_s)
    rows = facts(rep, lg)
    team_line = str((rep.team_comment or {}).get(lg) or "").strip() if not rep.win else ""
    if VS.has_score_words(team_line):
        team_line = ""
    all_bad = bool(team_line)                          # 输了而且全队都打得差：战报结果旁边那一句（roast.assign_team）就有
    tones = ("praise", "tease", "roast") + (("team",) if all_bad else ())
    system = SYSTEM[lg].format(persona=PERSONA[lg], chars=n, words=n, sec=int(budget_s), tone_guide=TONE_GUIDE[lg],
                               voice_rules=VOICE_RULES[lg].format(ban=_ban_text(lg)), mode_rule=MODE_RULE[lg][prof],
                               examples=_style_text(prof, lg, tones))
    place = VS._place_text(rep, lg) if prof == "arena" else ""
    if lg == "zh":
        lines = [f"模式：{MODE_NAME[lg][prof]}", f"结果：{'赢了' if rep.win else '输了'}" + (f"（小队第 {place}）" if place else ""),
                 f"我们这一队 {len(rows)} 人，按表现从好到差："]
        for i, r in enumerate(rows, 1):
            bits = [f"称呼：{r['call']}", f"语气：{TONE_NAME['zh'][r['tone']]}", f"英雄：{r['champ'] or '未知'}",
                    f"击杀/死亡/助攻：{r['kda']}"]
            if r["mvp"]:
                bits.append("本局最佳")
            if r["title"]:
                bits.append(f"称号：{r['title']}")
            if r["good"]:
                bits.append("强项：" + "、".join(r["good"]))
            if r["weak"]:
                bits.append("短板：" + r["weak"])
            if r["line"]:
                bits.append(f"战报短评：{r['line']}")
            lines.append(f"{i}. " + "；".join(bits))
        if all_bad:
            lines.append("全队都打得差" + (f"（战报里的全队一句：{team_line}）" if team_line else ""))
        if recent:
            lines.append("最近几局用过的开头，别重复：" + " / ".join(recent))
        lines.append("写这局的赛后语音台词。")
    else:
        lines = [f"Mode: {MODE_NAME[lg][prof]}", f"Result: {'win' if rep.win else 'loss'}" + (f" (squad finished {place})" if place else ""),
                 f"Our team, {len(rows)} players, best to worst:"]
        for i, r in enumerate(rows, 1):
            bits = [f"call name: {r['call']}", f"tone: {TONE_NAME['en'][r['tone']]}", f"champion: {r['champ'] or 'unknown'}",
                    f"kills/deaths/assists: {r['kda']}"]
            if r["mvp"]:
                bits.append("MVP")
            if r["title"]:
                bits.append(f"title: {r['title']}")
            if r["good"]:
                bits.append("strengths: " + ", ".join(r["good"]))
            if r["weak"]:
                bits.append("weak spot: " + r["weak"])
            if r["line"]:
                bits.append(f"report note: {r['line']}")
            lines.append(f"{i}. " + "; ".join(bits))
        if all_bad:
            lines.append("The whole team played badly" + (f" (report's team line: {team_line})" if team_line else ""))
        if recent:
            lines.append("Openings used in recent games, do not repeat: " + " / ".join(recent))
        lines.append("Write this game's post-game voice lines.")
    return system, "\n".join(lines)


TEST_PROMPT = {"zh": ("你是英雄联盟赛后语音解说。只输出一句不超过 30 个字的纯文本。", "用一句俏皮话告诉大家：AI 语音已经接通了。"),
               "en": ("You are a League of Legends post-game voice caster. Output one plain sentence of at most 15 words.",
                      "Tell everyone, playfully, that the AI voice is connected.")}


# ---------------------------------------------------------------- 输出检查
_MD_RE = re.compile(r"(^#|\n#|^\s*[-*•]\s|\n\s*[-*•]\s|^\s*\d+[.)、]\s|\n\s*\d+[.)、]\s|\[[^\]]*\]\(|<[^>]+>|\|)")
_EMPH_RE = re.compile(r"\*\*|__|`")                  # 加粗 / 代码标记：去掉就能念（QA m6）；列表、标题、链接才整段不要
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")   # 控制字符会让 SSML 不合法（QA m3）
# 兜底的极少数侮辱性词（提示词里已经不许；模型还是写了 → 这段不要，QA m5）
_BLOCK_ZH = ("支那", "黑鬼", "尼哥", "傻逼", "煞笔", "死妈")
_BLOCK_EN = re.compile(r"\b(nigg(?:er|a)s?|faggots?|fags?|retards?|chinks?|trann(?:y|ies))\b", re.I)
_CJK_RE = re.compile(r"[㐀-鿿豈-﫿]")
_SENT_RE = {"zh": re.compile(r"[^。！？!?…]+[。！？!?…]+[”’]?"), "en": re.compile(r"[^.!?]+[.!?]+[\"']?")}


def clean(text, lang: str, budget_s: float = VS.MAX_S, profile: str = "", cut: bool = False) -> str:
    """模型的输出 → 能念的台词；不合格抛 AIError("bad_output")：
    纯文本（不许列表 / 标题 / 链接 / 标签；加粗记号去掉）、去掉 emoji 和控制字符、语言对得上、不碰评分类的词、没有 AI 腔（`ai_ese`）、
    合这个模式的规矩（profile = sr / aram / arena，和句子池同一套 `mode_ok`）、念得完（超了在句末截，截不出来就不要）。
    cut = 模型写到一半被截断：只留完整的句子。"""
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
    if any(w in s for w in _BLOCK_ZH) or _BLOCK_EN.search(s):
        raise AIError("bad_output", "text_tone")
    if ai_ese(s):
        raise AIError("bad_output", "text_ai_ese")
    if profile and not VS.mode_ok({"zh": s, "en": s, "mode": "any"}, profile):
        raise AIError("bad_output", "text_mode")
    cjk = len(_CJK_RE.findall(s))
    if lg == "en" and cjk:
        raise AIError("bad_output", "text_lang")
    if lg == "zh" and cjk < 4:
        raise AIError("bad_output", "text_lang")
    if VS.estimate(s, lg) <= budget_s:
        return VS._ensure_end(s, lg)
    sents = [m.group(0).strip() for m in _SENT_RE[lg].finditer(s)]
    out = ""
    for x in sents:
        nxt = (out + ("" if lg == "zh" else " ") + x).strip() if out else x
        if VS.estimate(nxt, lg) > budget_s:
            break
        out = nxt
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
    recent = [x for x in C.recent_ids(rep.game_id, HIST_KEY) if isinstance(x, str)][-5:]
    system, user = prompt(rep, lg, budget_s, recent)
    r = deepseek_chat(s, system, user, deadline)
    if on_tokens is not None:
        on_tokens(r["tok_in"], r["tok_out"])
    text = clean(r["text"], lg, VS.MAX_S, profile=_profile(rep), cut=r.get("cut", False))
    return {"lang": lg, "text": text, "parts": [("ai", text)], "est": round(VS.estimate(text, lg), 2),
            "ids": {HIST_KEY: opener(text)}, "skip": "", "ai": True}


def ai_test_text(lang: str, s: dict, deadline: float | None = None, on_tokens=None) -> str:
    lg = "zh" if lang == "zh" else "en"
    system, user = TEST_PROMPT[lg]
    r = deepseek_chat(s, system, user, deadline)
    if on_tokens is not None:
        on_tokens(r["tok_in"], r["tok_out"])
    return clean(r["text"], lg, VS.MAX_S, cut=r.get("cut", False))


def ai_clip(text: str, lang: str, s: dict, volume: float = 1.0, deadline: float | None = None, on_chars=None):
    """Azure 念 → tts.Clip（48 kHz 双声道）。念出来超过 MAX_S → 语速加快再合成一次；还超 → AIError。"""
    vid = voice_for(s, lang)
    voice = tts.Voice(vid, vid, "-".join(vid.split("-")[:2]), "azure")
    wav = azure_tts(s, text, vid, deadline)
    if on_chars is not None:
        on_chars(len(text))
    pcm = tts.to_pcm48(wav, volume)
    clip = tts.Clip(pcm, max(0.0, tts.pcm_seconds(pcm) - tts.LEAD_S - tts.TAIL_S), voice, text)
    if clip.seconds > VS.MAX_S:
        rate = f"+{min(40, int((clip.seconds / VS.MAX_S - 1) * 100) + 8)}%"
        wav = azure_tts(s, text, vid, deadline, rate=rate)
        if on_chars is not None:
            on_chars(len(text))
        pcm = tts.to_pcm48(wav, volume)
        clip = tts.Clip(pcm, max(0.0, tts.pcm_seconds(pcm) - tts.LEAD_S - tts.TAIL_S), voice, text)
        if clip.seconds > VS.MAX_S + 1.0:
            raise AIError("bad_output", "tts_too_long")
    return clip


def usage_path() -> str:
    from . import config
    return os.path.join(config.app_dir(), USAGE_FILE)
