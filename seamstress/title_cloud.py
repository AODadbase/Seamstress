"""离线称号 · 软件端（offline-titles/PLAN.md v2，PR 2）：没开软件的开黑队友，我的战报里也显示他装备的名人堂称号；我没开软件时同理。

- **写**：我装备的称号按 pid 同步到官方中转（`POST /titles/put`）。开软件拿到 pid 后续期一次、之后每天一次；装备 / 卸下 / 开关变了立刻写。
  失败（连不上、限流、5xx、回乱码）只在本机排队，指数退避重试（最长 1 小时一次），不弹窗。
- **设备密钥**：第一次用时随机 32 字节，存在 `title_key`（和 coins.json 同目录，权限 600）。不进日志、不进任何消息；中转只存它的 sha256。
  文件被删 / 改坏 → 生成新钥匙（中转那边会回 `pid_claimed`，界面给诊断码，见下）；读得到但写不进新钥匙（权限不对）→ 本次不上传。
- **被占用**：中转回 403 `pid_claimed`（第一次写入的钥匙不是这台电脑的）→ 状态 `claimed`，界面显示诊断码 `pid.kh`
  （kh = 本机钥匙的 sha256，拿到也写不进去），作者用 `cloudbot.titles_admin` 核对后锁回给本人。6 小时后自动再试一次。
- **读（预取）**：组队大厅阶段 PartySync 把成员的 pid 交给 `want()`，这里的后台线程批量查（`POST /titles/get`，≤ 10 个），缓存到内存。
  **结算路径只读缓存，永远不发网络请求**（`lookup()`）。查不到时退回「上次在房间里见到的称号」（`titles_seen.json`，7 天内）。
- 开关 `fame_cloud`：默认开；用自己部署的中转（relay_mode = custom）时默认关（PM）。关掉 → 不再上传、也不再去查队友的称号
  （不把队友的 pid 发给官方中转）；这台电脑上传过的 pid 各清一次（`titles_up.json` 记着，清完就删，不再续期，锁到 90 天过期）。
- 时间：排期（退避 / 续期 / 缓存新旧）用单调时钟，系统时间往回拨不会卡住；落盘的兜底缓存用墙上时间，读回时比现在还晚的当坏数据丢掉。
- 线程：`status / synced / key / next_put` 只由后台线程写（`poke` 例外，在锁里），party 线程只读 `view()`；GIL 下读到旧值无害。
- 只写官方中转（称号只存在那里）；还没有官方中转（OFFICIAL_RELAY 为空）→ 整个功能不动。
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import secrets
import threading
import time

from . import atomic

log = logging.getLogger(__name__)

KEY_FILE = "title_key"
SEEN_FILE = "titles_seen.json"
UP_FILE = "titles_up.json"           # 这台电脑上传过、还没清掉的 pid（关掉开关时只清这些）
KEY_RE = re.compile(r"^[0-9a-f]{64}$")
PID_RE = re.compile(r"^[0-9a-f]{16}$")
TITLE_RE = re.compile(r"^hf_[a-z0-9_]{1,21}$")
RENEW_SECS = 24 * 3600            # 续期间隔（中转 90 天过期）
CLAIMED_RETRY_SECS = 6 * 3600     # 被占用后多久再试一次（等作者锁回给本人）
BACKOFF_MIN, BACKOFF_MAX = 5.0, 3600.0
FETCH_FRESH_SECS = 10 * 60        # 同一个 pid 10 分钟内不重复查
CLOUD_KEEP_SECS = 6 * 3600        # 查到的结果在内存里用多久
SEEN_KEEP_SECS = 7 * 24 * 3600    # 房间里见过的称号的兜底有效期
SEEN_MAX = 200
GET_MAX = 10
POKE_MIN_SECS = 60.0              # poke（换装 / 打开设置）最快一分钟一次，不被反复点开设置刷爆中转的限流
LOOP_SECS = 30.0                  # 后台线程没事时多久醒一次（换装 / 大厅变化会立刻叫醒）
HTTP_TIMEOUT = 5.0


def kh_of(key: str) -> str:
    return hashlib.sha256(("seamstress-eq:" + key).encode()).hexdigest()


def enabled(g: dict | None) -> bool:
    """设置 `fame_cloud`：None（没动过）= 默认，官方中转开、自部署关；True / False = 用户选的。"""
    g = g or {}
    v = g.get("fame_cloud")
    if v is None:
        from . import config
        return config.relay_mode_of(g) != "custom"
    return bool(v)


def _http_post(url: str, body: dict, timeout: float):
    """→ (状态码, JSON 或 None)。连不上 / 超时 → 抛异常。"""
    import requests
    r = requests.post(url, json=body, timeout=timeout)
    try:
        j = r.json()
    except ValueError:
        j = None
    return r.status_code, j


def _retry_after(j, default: float) -> float:
    ra = j.get("retry_after") if isinstance(j, dict) else None
    return float(ra) if isinstance(ra, (int, float)) and not isinstance(ra, bool) and 0 < ra <= 86400 else default


def _write_private(path: str, text: str) -> bool:
    """钥匙文件：一开始就是 0600（不先按 umask 建再 chmod），写临时文件再替换。"""
    tmp = path + ".tmp"
    try:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        return True
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False


class TitleCloud(threading.Thread):
    """后台线程。party 线程只调 set_me / want / seen / lookup（都不联网、只拿一把小锁）。"""

    def __init__(self, cfg, coins, data_dir: str, http=None, clock=time.monotonic, base=None, wall=time.time):
        super().__init__(daemon=True, name="title-cloud")
        self.cfg = cfg
        self.coins = coins
        self.dir = data_dir
        self.http = http or _http_post
        self.clock = clock                      # 排期（单调）
        self.wall = wall                        # 落盘的兜底缓存（墙上时间）
        self._base = base                       # 测试用；None = config.official_relay()
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.halt = threading.Event()
        self.me = ""
        self.key = None                         # None = 还没读；"" = 读不了 / 存不下（本次不上传）
        self.status = "idle"                    # idle / off / ok / pending / claimed / error / no_relay
        self.synced = None                      # (pid, title) 中转上确认过的
        self.synced_t = 0.0
        self.attempted = None                   # 上一次尝试写的 (pid, title)
        self.next_put = 0.0
        self.hard = False                       # True = 中转明确叫等（429 / 被占用 / 400 / 404 / 501）：换装也不提前，只有 poke 能提前
        self.last_try = -1e18
        self.backoff = BACKOFF_MIN
        self.wanted: list = []
        self.cloud: dict = {}                   # pid -> (称号 "" = 没装备, 查到的时刻)
        self.asked: dict = {}                   # pid -> 上次去查的时刻
        self.recheck: set = set()               # 新进大厅的 pid：上次查超过 10 分钟就再查一次
        self.next_get = 0.0
        self.up = self._load_up()
        self.seen_d = self._load_seen()
        self._seen_dirty = False

    # ------------------------------------------------------------ party 线程调用（不联网）
    def set_me(self, pid: str):
        pid = str(pid or "")
        if PID_RE.match(pid) and pid != self.me:
            with self.lock:
                self.me = pid
                self.next_put, self.hard, self.backoff = 0.0, False, BACKOFF_MIN   # 换了账号：上一个账号的等待不算数
                self.status = "idle"
            self.wake.set()

    def want(self, pids):
        """大厅成员（不含我）：后台去查。"""
        ps = [p for p in dict.fromkeys(str(x or "") for x in pids or ()) if PID_RE.match(p) and p != self.me][:GET_MAX]
        with self.lock:
            if ps == self.wanted:
                return
            self.recheck |= set(ps) - set(self.wanted)
            self.recheck &= set(ps)
            self.wanted = ps
        if ps:
            self.wake.set()

    def seen(self, peers):
        """房间里在线的人报的称号（hello / hof_equip）→ 记下来当兜底（7 天）。peers = [{pid, hof}]。"""
        now = self.wall()
        with self.lock:
            for p in peers or ():
                pid, t = str((p or {}).get("pid") or ""), str((p or {}).get("hof") or "")
                if not PID_RE.match(pid) or pid == self.me or (t and not TITLE_RE.match(t)):
                    continue
                old = self.seen_d.get(pid)
                if not old or old[0] != t or now - old[1] > 3600:
                    self.seen_d[pid] = [t, now]
                    self._seen_dirty = True
            if len(self.seen_d) > SEEN_MAX:
                for k in sorted(self.seen_d, key=lambda k: self.seen_d[k][1])[:len(self.seen_d) - SEEN_MAX]:
                    del self.seen_d[k]
        if self._seen_dirty:
            self.wake.set()

    def lookup(self, pids) -> dict:
        """结算时用：{pid: 称号}，只读内存，**不联网**。中转查到的（6 小时内，含「没装备」）优先，其次房间里见过的（7 天内）。"""
        now, wall = self.clock(), self.wall()
        out = {}
        with self.lock:
            for pid in pids or ():
                pid = str(pid or "")
                c = self.cloud.get(pid)
                if c is not None and now - c[1] < CLOUD_KEEP_SECS:
                    t = c[0]
                else:
                    s = self.seen_d.get(pid)
                    t = s[0] if s and 0 <= wall - s[1] < SEEN_KEEP_SECS else ""
                if t and TITLE_RE.match(t):
                    out[pid] = t
        return out

    def view(self) -> dict:
        """设置页：{enabled, status, code}。code = 诊断码 pid.kh，只在被占用时给。"""
        on = enabled(self.cfg.general)
        with self.lock:
            st, me, key = self.status, self.me, self.key
        return {"enabled": on, "status": st if on else "off",
                "code": f"{me}.{kh_of(key)}" if st == "claimed" and me and key else ""}

    def poke(self):
        """换装 / 打开设置页 / 开关变了：尽快同步一次（被占用、限流、退避中也再试），但离上次尝试至少 1 分钟。"""
        with self.lock:
            self.next_put = min(self.next_put, self.last_try + POKE_MIN_SECS)
            self.backoff = BACKOFF_MIN
        self.wake.set()

    def stop(self):
        self.halt.set()
        self.wake.set()

    # ------------------------------------------------------------ 后台线程
    def base(self) -> str:
        if self._base is not None:
            return self._base
        from . import config
        return config.official_relay()

    def run(self):
        while not self.halt.is_set():
            try:
                self.step()
            except Exception:
                log.warning("离线称号同步出错", exc_info=True)
            self.wake.wait(LOOP_SECS)
            self.wake.clear()
        self._save_seen()

    def step(self):
        """一轮：写（需要的话）→ 查（需要的话）→ 落盘兜底缓存。测试直接调。"""
        now = self.clock()
        self._put_if_needed(now)
        self._get_if_needed(now)
        self._save_seen()

    def desired(self) -> str:
        if not enabled(self.cfg.general):
            return ""
        try:
            t = str(self.coins.fame_state().get("equipped") or "") if self.coins is not None else ""
        except Exception:
            return ""
        return t if TITLE_RE.match(t) else ""

    def _put_if_needed(self, now: float):
        with self.lock:
            me = self.me
        base = self.base()
        if not base:
            self.status = "no_relay"
            return
        if not me:
            return
        on = enabled(self.cfg.general)
        if not on and (self.synced is None or self.synced[0] != me):
            # 关着：只清这台电脑上传过、还没清掉的 pid（每个一次，清完就不再发、不续期）；
            # 从没上传过（含换了账号）→ 什么都不发（不为关掉功能的人在中转上建记录）
            self.status = "off"
            if me not in self.up:
                return
            self.synced = (me, "\0")              # 让下面按「要写空称号」走一次
        want = self.desired() if on else ""
        cur = (me, want)
        due = cur != self.synced or (on and now - self.synced_t >= RENEW_SECS)
        wait = now < self.next_put and (self.hard or cur == self.attempted)   # 退避中想写的值变了 → 不等；中转叫等 → 照等
        if not due or wait:
            if on and self.status in ("idle", "off"):
                self.status = "ok" if self.synced == cur else "pending"
            return
        key = self._key()
        if not key:
            self.status = "error"
            self.next_put, self.hard = now + BACKOFF_MAX, True
            return
        self.attempted, self.last_try, self.hard = cur, now, False
        try:
            code, j = self.http(base + "/titles/put", {"pid": me, "key": key, "title": want}, HTTP_TIMEOUT)
        except Exception as e:
            log.info("离线称号：连不上中转（%s），稍后重试", e.__class__.__name__)
            return self._retry(now)
        if code == 200 and isinstance(j, dict) and j.get("ok") is True:
            self.synced, self.synced_t, self.backoff, self.next_put = cur, now, BACKOFF_MIN, 0.0
            if on:
                self.status = "ok"
                self._mark_up(me, True)
            else:
                self.status = "off"
                self.synced = None                     # 关掉后清完一次就不再发
                self._mark_up(me, False)
            return
        err = j.get("error") if isinstance(j, dict) else None
        if code == 403 and err == "pid_claimed":
            log.info("离线称号：这个账号在中转上被另一把钥匙占用了")
            self.status = "claimed"
            self.next_put, self.hard = now + CLAIMED_RETRY_SECS, True
            if not on:                                 # 关着、清不了（不是我的锁）：不再试
                self.synced = None
                self._mark_up(me, False)
            return
        if code == 429:
            self.status = "pending"
            self.next_put, self.hard = now + _retry_after(j, self.backoff), True
            return
        if code in (400, 404, 501):              # 400 = 我们发错了（等到第二天）；404 / 501 = 中转还是旧版
            log.info("离线称号：中转回 %s，先不同步", code)
            self.status = "pending"
            self.next_put, self.hard = now + (BACKOFF_MAX if code != 400 else RENEW_SECS), True
            return
        log.info("离线称号：中转回 %s，稍后重试", code)
        self._retry(now)

    def _retry(self, now: float):
        self.status = "pending"
        self.hard = False
        self.next_put = now + self.backoff
        self.backoff = min(BACKOFF_MAX, self.backoff * 2)

    def _get_if_needed(self, now: float):
        base = self.base()
        if not base or now < self.next_get or not enabled(self.cfg.general):   # 关着 / 自部署默认：不把队友的 pid 发给官方中转
            return
        with self.lock:
            # 没查过的 → 查；刚进大厅的 → 上次查超过 10 分钟就再查；一直在的 → 缓存快过期才再查（对局中不反复查）
            todo = [p for p in self.wanted
                    if p not in self.asked
                    or (p in self.recheck and now - self.asked[p] >= FETCH_FRESH_SECS)
                    or now - self.asked[p] >= CLOUD_KEEP_SECS - FETCH_FRESH_SECS][:GET_MAX]
        if not todo:
            return
        try:
            code, j = self.http(base + "/titles/get", {"pids": todo}, HTTP_TIMEOUT)
        except Exception as e:
            log.info("离线称号：查队友称号连不上中转（%s）", e.__class__.__name__)
            self.next_get = now + 30
            return
        if code == 429:
            self.next_get = now + _retry_after(j, 60.0)
            return
        got = j.get("titles") if code == 200 and isinstance(j, dict) else None
        if not isinstance(got, dict):
            self.next_get = now + (30 if code != 200 else 60)
            return
        with self.lock:
            for p in todo:
                t = got.get(p)
                t = t if isinstance(t, str) and TITLE_RE.match(t) else ""
                self.cloud[p] = (t, now)
                self.asked[p] = now
                self.recheck.discard(p)
            if len(self.cloud) > SEEN_MAX:
                for k in sorted(self.cloud, key=lambda k: self.cloud[k][1])[:len(self.cloud) - SEEN_MAX]:
                    self.cloud.pop(k, None)
                    self.asked.pop(k, None)

    # ------------------------------------------------------------ 本机文件
    def _key(self) -> str:
        if self.key is not None:
            return self.key
        path = os.path.join(self.dir, KEY_FILE)
        try:
            with open(path, encoding="utf-8") as f:
                k = f.read().strip()
            if KEY_RE.match(k):
                self.key = k
                return k
            log.warning("离线称号：钥匙文件坏了，备份成 title_key.corrupt 再换一把新的（中转上之前的锁要等过期或找作者清）")
            try:
                os.replace(path, path + ".corrupt")
            except OSError:
                pass
        except FileNotFoundError:
            pass
        except OSError:
            log.warning("离线称号：钥匙文件读不了（权限？），这次不上传")
            self.key = ""
            return ""
        k = secrets.token_hex(32)
        if not _write_private(path, k):
            log.warning("离线称号：钥匙文件写不进去，这次不上传")
            self.key = ""
            return ""
        self.key = k
        return k

    def _load_up(self) -> set:
        try:
            with open(os.path.join(self.dir, UP_FILE), encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return set()
        return {str(p) for p in d if PID_RE.match(str(p))} if isinstance(d, list) else set()

    def _mark_up(self, pid: str, on: bool):
        n = set(self.up) | {pid} if on else set(self.up) - {pid}
        if n == self.up:
            return
        self.up = n
        atomic.write_text(os.path.join(self.dir, UP_FILE), json.dumps(sorted(n)))

    def _load_seen(self) -> dict:
        now = self.wall()
        path = os.path.join(self.dir, SEEN_FILE)
        try:
            with open(path, encoding="utf-8") as f:
                d = json.load(f)
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            log.info("离线称号：兜底缓存读不了，从空的开始")
            return {}
        out = {}
        if isinstance(d, dict):
            for k, v in d.items():
                if (PID_RE.match(str(k)) and isinstance(v, list) and len(v) == 2 and isinstance(v[0], str)
                        and (not v[0] or TITLE_RE.match(v[0])) and isinstance(v[1], (int, float)) and not isinstance(v[1], bool)
                        and v[1] <= now + 60):           # 比现在还晚（时钟跑偏 / 改过的文件）→ 丢掉，不然永远不过期

                    out[str(k)] = [v[0], float(v[1])]
        return out

    def _save_seen(self):
        with self.lock:
            if not self._seen_dirty:
                return
            data = json.dumps(self.seen_d, separators=(",", ":"))
            self._seen_dirty = False
        if not atomic.write_text(os.path.join(self.dir, SEEN_FILE), data):
            with self.lock:
                self._seen_dirty = True
