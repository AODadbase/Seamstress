"""语音合成（2.1.2 R212）：只用系统自带的免费声音，离线、不联网、不要任何 key。

- Windows：SAPI 5（`comtypes`，安装包里本来就有）。除了经典的桌面声音（英文系统一般是 David / Zira；中文系统自带
  Huihui），还会列出 Windows 10 / 11 "语音包"里的 OneCore 声音（Huihui / Yaoyao / Kangkang …，装了中文语音包才有）。
- macOS：系统的 `say` 命令（Tingting = 普通话；Meijia = 台湾国语；Sinji = 粤语；英文有 Samantha 等）。
- 其他系统（只用于开发 / 生成样例）：`espeak-ng`（装了才有）。

输出统一成 Discord 要的格式：48 kHz、双声道、16 位小端 PCM（`to_pcm48`），顺带做峰值归一化、音量、前后留白。
一个声音念多快因声音而异，`synth()` 返回实测时长，`voice_script` 的估计偏差由调用方据此校正。

所有平台相关的东西都在函数里面导入：缺了任何一个，只是"没有可用的声音"，不会让程序起不来。
"""
from __future__ import annotations

import array
import io
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import wave
from dataclasses import dataclass, field

log = logging.getLogger(__name__)

RATE = 48000                 # Discord：48 kHz
CHANNELS = 2                 # 双声道
LEAD_S, TAIL_S = 0.25, 0.35  # 前后留白（刚连上时开头几十毫秒容易被吃掉）
PEAK = 0.89                  # 峰值归一化到约 -1 dBFS，再乘音量
SYNTH_TIMEOUT = 25.0         # 合成一次最多等这么久


@dataclass
class Voice:
    id: str                  # 引擎内的唯一标识（SAPI 的注册表 token id / macOS 的声音名 / espeak 的声音名）
    name: str                # 给人看的名字
    lang: str                # BCP-47 风格：zh-CN / zh-TW / zh-HK / en-US …（认不出为 ""）
    engine: str
    extra: dict = field(default_factory=dict)

    def to_json(self) -> dict:
        return {"id": self.id, "name": self.name, "lang": self.lang, "engine": self.engine}


def lang_group(lang: str) -> str:
    """zh-CN / zh-TW → "zh"（粤语 zh-HK / yue 也归 zh，但排在普通话后面）；en-* → "en"；其他原样的前两个字母。"""
    s = str(lang or "").replace("_", "-").lower()
    if s.startswith(("zh", "cmn", "yue")):
        return "zh"
    return s[:2]


def _zh_rank(lang: str) -> int:
    s = str(lang or "").replace("_", "-").lower()
    if s in ("zh-cn", "zh-hans", "cmn", "zh", "zh-sg") or s.startswith("cmn"):
        return 0
    if s in ("zh-tw", "zh-hant"):
        return 1
    return 2                                         # 粤语等：念普通话台词会走样，最后才用


# ---------------------------------------------------------------- 引擎
class Engine:
    name = "base"

    def available(self) -> bool:
        return False

    def voices(self) -> list:
        return []

    def synth(self, text: str, voice: Voice, rate: int = 0) -> bytes:
        """→ WAV 文件的字节（任意采样率、单 / 双声道、16 位）。rate：-5…+5，0 = 这个声音的默认语速。"""
        raise NotImplementedError


class SapiEngine(Engine):
    """Windows SAPI 5（经 comtypes 调 COM）。每次调用在当前线程里 CoInitialize。"""
    name = "sapi"
    ONECORE = r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech_OneCore\Voices"
    LCID = {0x804: "zh-CN", 0x404: "zh-TW", 0xC04: "zh-HK", 0x1004: "zh-SG", 0x409: "en-US", 0x809: "en-GB",
            0xC09: "en-AU", 0x1009: "en-CA", 0x4009: "en-IN", 0x1809: "en-IE", 0x411: "ja-JP", 0x412: "ko-KR",
            0xC0A: "es-ES", 0x80A: "es-MX", 0x40C: "fr-FR", 0x407: "de-DE"}

    def available(self) -> bool:
        if sys.platform != "win32":
            return False
        try:
            import comtypes.client  # noqa: F401
            return True
        except Exception:
            return False

    @staticmethod
    def _com():
        import comtypes
        import comtypes.client as cc
        comtypes.CoInitialize()
        return comtypes, cc

    def _lang_of(self, token) -> str:
        try:
            raw = str(token.GetAttribute("Language") or "")
        except Exception:
            return ""
        for part in raw.split(";"):
            try:
                code = int(part.strip(), 16)
            except ValueError:
                continue
            if code in self.LCID:
                return self.LCID[code]
        return ""

    def _tokens(self, cc) -> list:
        """[(token, 来源)]：先桌面声音，再 OneCore 声音（名字重复的只留桌面那个）。"""
        out = []
        v = cc.CreateObject("SAPI.SpVoice")
        toks = v.GetVoices()
        for i in range(toks.Count):
            out.append((toks.Item(i), "desktop"))
        try:
            cat = cc.CreateObject("SAPI.SpObjectTokenCategory")
            cat.SetId(self.ONECORE, False)
            toks = cat.EnumerateTokens()
            for i in range(toks.Count):
                out.append((toks.Item(i), "onecore"))
        except Exception:
            log.debug("读不到 OneCore 声音", exc_info=True)
        return out

    def voices(self) -> list:
        if not self.available():
            return []
        comtypes, cc = self._com()
        try:
            out, names = [], set()
            for tok, src in self._tokens(cc):
                try:
                    nm = str(tok.GetDescription())
                except Exception:
                    continue
                key = re.sub(r"\s*(Desktop|- .*)$", "", nm).strip().lower()
                if key in names:
                    continue
                names.add(key)
                out.append(Voice(str(tok.Id), nm, self._lang_of(tok), self.name, {"src": src}))
            return out
        except Exception:
            log.info("列 SAPI 声音失败", exc_info=True)
            return []
        finally:
            comtypes.CoUninitialize()

    def synth(self, text: str, voice: Voice, rate: int = 0) -> bytes:
        comtypes, cc = self._com()
        fd, path = tempfile.mkstemp(suffix=".wav", prefix="seam-tts-")
        os.close(fd)
        try:
            sp = cc.CreateObject("SAPI.SpVoice")
            tok = next((t for t, _src in self._tokens(cc) if str(t.Id) == voice.id), None)
            if tok is None:
                raise RuntimeError("voice_gone")
            sp.Voice = tok
            sp.Rate = max(-10, min(10, int(rate)))
            sp.Volume = 100
            stream = cc.CreateObject("SAPI.SpFileStream")
            try:
                stream.Format.Type = 38                     # SAFT48kHz16BitMono（设不上就用默认格式，后面统一重采样）
            except Exception:
                log.debug("SAPI 输出格式设不上，用默认格式", exc_info=True)
            stream.Open(path, 3, False)                     # SSFMCreateForWrite
            try:
                sp.AudioOutputStream = stream
                sp.Speak(text, 16)                          # SVSFIsNotXML：名字里的 < > & 不当标记
            finally:
                stream.Close()
            with open(path, "rb") as f:
                return f.read()
        finally:
            try:
                os.remove(path)
            except OSError:
                pass
            comtypes.CoUninitialize()


class SayEngine(Engine):
    """macOS `say`。`say -v '?'` 一行一个声音：名字、地区代码、# 示例句。"""
    name = "say"
    LINE_RE = re.compile(r"^(?P<name>.+?)\s+(?P<lang>[a-z]{2,3}[_-][A-Za-z0-9]+)\s+#")
    WPM = 185                                               # say 的默认语速大约 175–200 词 / 分

    def _bin(self) -> str:
        return shutil.which("say") or ("/usr/bin/say" if os.path.exists("/usr/bin/say") else "")

    def available(self) -> bool:
        return sys.platform == "darwin" and bool(self._bin())

    def voices(self) -> list:
        if not self.available():
            return []
        try:
            r = subprocess.run([self._bin(), "-v", "?"], capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            return []
        return self.parse(r.stdout)

    @classmethod
    def parse(cls, txt: str) -> list:
        out = []
        for line in str(txt or "").splitlines():
            m = cls.LINE_RE.match(line.strip())
            if m:
                nm = m.group("name").strip()
                out.append(Voice(nm, nm, m.group("lang").replace("_", "-"), cls.name))
        return out

    def synth(self, text: str, voice: Voice, rate: int = 0) -> bytes:
        d = tempfile.mkdtemp(prefix="seam-tts-")
        try:
            src, out = os.path.join(d, "in.txt"), os.path.join(d, "out.wav")
            with open(src, "w", encoding="utf-8") as f:
                f.write(text)
            wpm = int(self.WPM * (1 + 0.08 * max(-5, min(5, int(rate)))))
            subprocess.run([self._bin(), "-v", voice.id, "-r", str(wpm), "-o", out, "--file-format=WAVE",
                            f"--data-format=LEI16@{RATE}", "-f", src], check=True, capture_output=True, timeout=SYNTH_TIMEOUT)
            with open(out, "rb") as f:
                return f.read()
        finally:
            shutil.rmtree(d, ignore_errors=True)


class EspeakEngine(Engine):
    """espeak-ng（开发环境 / Linux；Windows 和 macOS 的正式版不用它）。"""
    name = "espeak"
    LANGS = {"cmn": "zh-CN", "yue": "zh-HK", "en-us": "en-US", "en": "en-GB"}
    SPEED = {"zh": 260, "en": 165}           # 词 / 分；量过：cmn 260 ≈ 4.5 字 / 秒，英文 165 ≈ 2.7 词 / 秒

    def _bin(self) -> str:
        return shutil.which("espeak-ng") or ""

    def available(self) -> bool:
        return sys.platform not in ("win32", "darwin") and bool(self._bin())

    def voices(self) -> list:
        return [Voice(k, f"espeak-ng {k}", v, self.name) for k, v in self.LANGS.items()] if self.available() else []

    def synth(self, text: str, voice: Voice, rate: int = 0) -> bytes:
        base = self.SPEED.get(lang_group(voice.lang), 165)
        speed = int(base * (1 + 0.08 * max(-5, min(5, int(rate)))))
        r = subprocess.run([self._bin(), "-v", voice.id, "-s", str(speed), "--stdout", text], capture_output=True,
                           check=True, timeout=SYNTH_TIMEOUT)
        return r.stdout


ENGINES = (SapiEngine, SayEngine, EspeakEngine)


def engine() -> Engine | None:
    """这台电脑上能用的引擎（每个系统最多一个）。"""
    for cls in ENGINES:
        try:
            e = cls()
            if e.available():
                return e
        except Exception:
            log.debug("TTS 引擎 %s 检查失败", cls.__name__, exc_info=True)
    return None


_voice_cache: dict = {}
_cache_lock = threading.Lock()


def voices(eng: Engine | None = None, refresh: bool = False) -> list:
    eng = eng or engine()
    if eng is None:
        return []
    with _cache_lock:
        if refresh or eng.name not in _voice_cache:
            try:
                _voice_cache[eng.name] = list(eng.voices())
            except Exception:
                log.info("列声音失败", exc_info=True)
                _voice_cache.pop(eng.name, None)              # 出错不缓存空表：下次再问
                return []
        return list(_voice_cache[eng.name])


# 自动选声音（R212 fix S2b）：macOS 的 `say -v '?'` 按字母排，第一个往往是 Albert / Eddy 这类趣味声音。
# 先用这些标准声音；趣味声音（Albert、Bad News、Zarvox…）和 Eddy / Flo / Grandma… 这一家（"Eddy (Chinese (China mainland))"）只在没别的时才用。
PREFERRED = {"zh": ("Tingting", "Ting-Ting", "Meijia", "Mei-Jia"), "en": ("Samantha", "Alex")}
NOVELTY = frozenset({"albert", "bad news", "bahh", "bells", "boing", "bubbles", "cellos", "deranged", "good news", "hysterical",
                     "jester", "organ", "pipe organ", "superstar", "trinoids", "whisper", "wobble", "zarvox"})
NOVELTY_FAMILY = frozenset({"eddy", "flo", "grandma", "grandpa", "reed", "rocko", "sandy", "shelley"})


def _base_name(v: Voice) -> str:
    return re.sub(r"\s*\(.*$", "", str(v.name or "")).strip().lower()


def _auto_rank(v: Voice, grp: str) -> tuple:
    """越小越先：(趣味声音?, 中文方言顺序 / 不是美式英语?, 首选名单里的位置)。"""
    base = _base_name(v)
    novelty = 2 if base in NOVELTY else 1 if base in NOVELTY_FAMILY else 0
    pref = [p.lower() for p in PREFERRED.get(grp, ())]
    idx = pref.index(base) if base in pref else len(pref)
    sub = _zh_rank(v.lang) if grp == "zh" else (0 if str(v.lang).replace("_", "-").lower() == "en-us" else 1)
    return (novelty, sub, idx)


def pick(vs: list, lang: str, want: str = "") -> Voice | None:
    """按台词语言挑声音：设置里选了、而且语言对得上 → 用它；否则自动：标准声音（Tingting / Meijia / Samantha / Alex）优先，
    中文按 普通话 > 台湾国语 > 粤语，趣味声音最后。"""
    grp = lang_group(lang)
    same = [v for v in vs if lang_group(v.lang) == grp]
    if want:
        hit = next((v for v in same if v.id == want), None)
        if hit:
            return hit
    same.sort(key=lambda v: _auto_rank(v, grp))           # 稳定排序：同档按系统列出的顺序
    return same[0] if same else None


# ---------------------------------------------------------------- 音频处理
def _audioop():
    try:
        import audioop                           # 3.12：标准库（3.13 起由 audioop-lts 提供，discord.py 依赖它）
        return audioop
    except Exception:
        return None


def read_wav(data: bytes) -> tuple:
    """WAV 字节 → (16 位样本 bytes, 采样率, 声道数)。只认 PCM 16 位（三个引擎都输出这个）。"""
    with wave.open(io.BytesIO(data), "rb") as w:
        if w.getsampwidth() != 2:
            raise ValueError("not 16-bit PCM")
        return w.readframes(w.getnframes()), w.getframerate(), w.getnchannels()


def _to_mono(pcm: bytes, ch: int) -> array.array:
    a = array.array("h")
    a.frombytes(pcm)
    if sys.byteorder == "big":
        a.byteswap()
    if ch == 1:
        return a
    return array.array("h", (int(sum(a[i:i + ch]) / ch) for i in range(0, len(a) - ch + 1, ch)))


def _resample(a: array.array, src: int, dst: int) -> array.array:
    if src == dst or not a:
        return a
    op = _audioop()
    if op is not None:
        b = a.tobytes() if sys.byteorder == "little" else _swapped(a)
        out, _st = op.ratecv(b, 2, 1, src, dst, None)
        r = array.array("h")
        r.frombytes(out)
        if sys.byteorder == "big":
            r.byteswap()
        return r
    n = int(len(a) * dst / src)
    step = src / dst
    last = len(a) - 1
    r = array.array("h", bytes(2 * n))
    for i in range(n):                           # 线性插值（只在没有 audioop 时走这里）
        x = i * step
        j = int(x)
        f = x - j
        y = a[j] if j >= last else a[j] + (a[j + 1] - a[j]) * f
        r[i] = int(y)
    return r


def _swapped(a: array.array) -> bytes:
    b = array.array("h", a)
    b.byteswap()
    return b.tobytes()


def to_pcm48(wav: bytes, volume: float = 1.0) -> bytes:
    """任意 16 位 WAV → 48 kHz 双声道 16 位小端 PCM（Discord 的格式）：转单声道 → 重采样 → 峰值归一化 × 音量 → 复制成双声道 →
    前后留白。"""
    pcm, sr, ch = read_wav(wav)
    a = _resample(_to_mono(pcm, ch), sr, RATE)
    peak = max((abs(x) for x in a), default=0)
    vol = max(0.0, min(1.0, float(volume)))
    gain = (PEAK * 32767 / peak) * vol if peak else 0.0
    if gain != 1.0:
        op = _audioop()
        if op is not None:
            b = op.mul(a.tobytes() if sys.byteorder == "little" else _swapped(a), 2, gain)
            a = array.array("h")
            a.frombytes(b)
            if sys.byteorder == "big":
                a.byteswap()
        else:
            a = array.array("h", (max(-32768, min(32767, int(x * gain))) for x in a))
    st = array.array("h", bytes(4 * len(a)))
    st[0::2] = a
    st[1::2] = a
    if sys.byteorder == "big":
        st.byteswap()
    lead = bytes(int(RATE * LEAD_S) * CHANNELS * 2)
    tail = bytes(int(RATE * TAIL_S) * CHANNELS * 2)
    return lead + st.tobytes() + tail


def pcm_seconds(pcm: bytes) -> float:
    return len(pcm) / float(RATE * CHANNELS * 2)


def wav_seconds(wav: bytes) -> float:
    with wave.open(io.BytesIO(wav), "rb") as w:
        return w.getnframes() / float(w.getframerate() or 1)


def pcm_to_wav(pcm: bytes) -> bytes:
    """48 kHz 双声道 PCM → WAV 字节（试听 / 样例文件）。"""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(CHANNELS)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm)
    return buf.getvalue()


# ---------------------------------------------------------------- 一次合成
@dataclass
class Clip:
    pcm: bytes               # 48 kHz 双声道 16 位
    seconds: float           # 念的部分（不含留白）
    voice: Voice
    text: str


def synth(text: str, voice: Voice, eng: Engine, volume: float = 1.0, rate: int = 0) -> Clip:
    wav = eng.synth(text, voice, rate)
    pcm = to_pcm48(wav, volume)
    return Clip(pcm, max(0.0, pcm_seconds(pcm) - LEAD_S - TAIL_S), voice, text)


def play_local(pcm: bytes) -> bool:
    """在这台电脑上放一遍（设置里的"试听"）：交给 pygame（程序本来就用它放音效），不等放完。"""
    try:
        import pygame
        if not pygame.mixer.get_init():
            pygame.mixer.init()
        fd, path = tempfile.mkstemp(suffix=".wav", prefix="seam-voice-")
        with os.fdopen(fd, "wb") as f:
            f.write(pcm_to_wav(pcm))
        snd = pygame.mixer.Sound(path)
        try:
            os.remove(path)
        except OSError:
            pass
        snd.play()
        return True
    except Exception:
        log.info("试听播放失败", exc_info=True)
        return False
