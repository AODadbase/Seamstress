"""R211 fix：本机小文件的安全写盘。

- 每次写都用**独立的临时文件**（同目录，`<名字>.<随机>.tmp`），写完 `os.replace` 换上去：读的人永远看到一份完整的文件。
- 写的时候拿一把**跨进程的文件锁**（锁文件在系统临时目录，按目标路径取名，不在数据目录里留东西）：
  两个 App 同时开着、或者同一个进程里两条线程同时保存，也只会一个接一个地换，不会写坏。
- 拿不到锁（超时 / 系统不支持）也照样写：独立临时文件 + 原子替换本身就不会产生半个文件。
"""
from __future__ import annotations

import contextlib
import hashlib
import logging
import os
import tempfile
import threading
import time

log = logging.getLogger(__name__)

LOCK_WAIT = 5.0
_tlocks: dict = {}
_tguard = threading.Lock()


def _thread_lock(key: str) -> threading.Lock:
    with _tguard:
        return _tlocks.setdefault(key, threading.Lock())


def lock_path(path: str) -> str:
    key = hashlib.sha1(os.path.normcase(os.path.abspath(path)).encode("utf-8", "replace")).hexdigest()[:16]
    return os.path.join(tempfile.gettempdir(), f"seamstress-{key}.lock")


def _try_lock(f) -> bool:
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _unlock(f) -> None:
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass


@contextlib.contextmanager
def file_lock(path: str, wait: float = LOCK_WAIT):
    """同一个目标文件的写操作一个接一个（本进程线程锁 + 跨进程文件锁）。yield 是否拿到了跨进程锁。"""
    tl = _thread_lock(os.path.normcase(os.path.abspath(path)))
    got_t = tl.acquire(timeout=max(0.0, wait))
    f = None
    got = False
    try:
        try:
            f = open(lock_path(path), "a+b")
            end = time.monotonic() + max(0.0, wait)
            while not (got := _try_lock(f)) and time.monotonic() < end:
                time.sleep(0.02)
        except OSError:
            log.debug("文件锁不可用：%s", path, exc_info=True)
        yield got
    finally:
        if f is not None:
            if got:
                _unlock(f)
            f.close()
        if got_t:
            tl.release()


# Windows：别的进程 / 线程正开着目标文件读的那一瞬间，os.replace 和 open 都会报 PermissionError（共享冲突），
# 稍等再试即可；不是文件坏了。
SHARE_RETRY_S = 1.0


def _replace(src: str, dst: str) -> None:
    end = time.monotonic() + SHARE_RETRY_S
    while True:
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if time.monotonic() >= end:
                raise
            time.sleep(0.02)


def read_text(path: str) -> str:
    """读整个文本文件；Windows 上碰到正在替换时的短暂共享冲突会重试（最多 SHARE_RETRY_S 秒）。
    文件不存在照常抛 FileNotFoundError。"""
    end = time.monotonic() + SHARE_RETRY_S
    while True:
        try:
            with open(path, encoding="utf-8") as f:
                return f.read()
        except PermissionError:
            if time.monotonic() >= end:
                raise
            time.sleep(0.02)


def write_text(path: str, text: str) -> bool:
    """原子写入（独立临时文件 + 锁 + 替换）。成功 → True；失败只记日志 → False。"""
    tmp = None
    try:
        d = os.path.dirname(os.path.abspath(path))
        os.makedirs(d, exist_ok=True)
        with file_lock(path):
            fd, tmp = tempfile.mkstemp(prefix=os.path.basename(path) + ".", suffix=".tmp", dir=d)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
            _replace(tmp, path)
            tmp = None
        return True
    except OSError:
        log.warning("写文件失败：%s", path, exc_info=True)
        return False
    finally:
        if tmp:
            with contextlib.suppress(OSError):
                os.remove(tmp)


def is_temp_of(path: str, name: str) -> bool:
    """`name` 是不是 `path` 的临时文件（旧的固定名 `<名字>.tmp` 或新的 `<名字>.<随机>.tmp`）。"""
    base = os.path.basename(path)
    return name.startswith(base + ".") and name.endswith(".tmp")
