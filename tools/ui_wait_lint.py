"""CI 防呆：UI 测试里「做完动作马上读接口记录」的写法（2026-12-29）。

起因：tests/ui、tests/flow_tester 用 page.route 桩住 /api/**，在桩里把调用记进列表（P.calls、calls(P, name)、saved）。
Playwright sync API 的路由桩只在某个 Playwright 调用进行中才会执行：点完 / 按完 / P.js 触发请求后立刻读列表，
或者只 wait_for_timeout(N) 一下就断言列表里「有」，慢的 CI 机器上请求还没被桩处理，列表是空的 / 旧的。已经红过三次。

规则（AST，只用标准库）：同一个语句块里，引用了调用记录（名字 calls、属性 .calls、变量 saved）的 assert，
或「喂给后面 assert 的赋值」，往前找（跳过中间不调 Playwright 的 assert / 赋值）碰到的第一条语句不能是：
  (a) UI 动作：.click/.press/.type/.fill/.dispatch_event/.down/.up/.move/.wheel/.hover/.dblclick/.tap/.check/
      .select_option/.set_input_files，或 .js(...)/.evaluate(...)；
  (b) 光秃秃的 wait_for_timeout(...)。
前面是 wait_until(...)、quiet(...)、任何 wait_for_* / expect_* 调用、last_patch / wait_saved / wait_patch / called，
或者 x = wait_until(...) 这种赋值，都算等过了。肯定会发的用 wait_until 等条件；要证明「没发」/ 防抖后的精确条数，
用 quiet(page, ms, why) 写明原因（见 tests/ui/ui_wait.py）。

启发式（压误报）：
- 一个动作后面连着几条读记录的 assert，只报第一条（同一个动作只算一处）；
- assert 自己里面就调了等待 helper（assert called(P, x) and y not in P.calls：先等到 x 再读）不报；
- 「往前找」跳过的语句：assert（哪怕里面有 P.js 查询；但 assert 里调了 wait_until / last_patch 之类算等过），以及右边不含 Playwright 调用的赋值，比如 got = calls(P, "x")；
- 赋值右边含 .js / .evaluate（r = P.js(...)）当作查询：测试要用返回值，返回 Promise 的（importLink 之类）会一直等到
  fetch 回来，路由桩已经跑过；停在这里不报。单独一行的 P.js(...)（不要返回值）才算动作；
- 赋值右边含 click 等动作算动作，含 wait_until / 等待类 helper 算等过；lambda 里的调用不算（此刻没执行），
  x = lambda: ... calls ... 也不算读记录；
- 引用记录的赋值只有在同一块后面有 assert 用到它的目标名时才检查（只是存下来不断言的不管）；
- 其它语句（for / with / if / 调用别的 helper，比如 TS.open_sec(P, ...)）一律当作「看不清」，不报。
已知漏报：helper 内部点了按钮再返回（看不进函数体）；r = P.js("() => { btn.click(); return 1 }") 这种既点又取值的；
记录挂在别的属性上（test_nav.py 的 a.saved：规则只认名字 saved）；读记录包在自定义 helper 里
（patches(P)、saves(P)、names(P)、P.n(...)）；动作和断言隔着 if / for / with 块。

用法：
    python tools/ui_wait_lint.py            # 扫 tests/ui/*.py 和 tests/flow_tester/*.py，有问题退出 1
    python tools/ui_wait_lint.py a.py b.py  # 扫指定文件
    python tools/ui_wait_lint.py --list     # 只打印，总是退出 0
"""
import ast
import glob
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_GLOBS = ("tests/ui/*.py", "tests/flow_tester/*.py")

ACTIONS = {"click", "press", "type", "fill", "dispatch_event", "down", "up", "move", "wheel", "hover",
           "dblclick", "tap", "check", "select_option", "set_input_files"}
SCRIPTS = {"js", "evaluate"}
WAIT_HELPERS = {"wait_until", "quiet", "last_patch", "wait_saved", "wait_patch", "called"}   # called：test_update_ui.py 里轮询到出现为止
RECORD_NAMES = {"calls", "saved"}          # 名字 calls / saved
RECORD_ATTRS = {"calls"}                   # 属性 .calls


def _fname(call):
    f = call.func
    if isinstance(f, ast.Attribute):
        return f.attr
    if isinstance(f, ast.Name):
        return f.id
    return None


def call_kind(call):
    """一个调用是什么：'sleep'（wait_for_timeout）、'wait'（等条件）、'act'（UI 动作）、'js'（.js / .evaluate）、None（别的）。"""
    n = _fname(call)
    if n is None:
        return None
    if n == "wait_for_timeout":
        return "sleep"
    if n in WAIT_HELPERS or n.startswith("wait_for") or n.startswith("expect"):
        return "wait"
    if isinstance(call.func, ast.Attribute) and n in ACTIONS:
        return "act"
    if isinstance(call.func, ast.Attribute) and n in SCRIPTS:
        return "js"
    return None


def _walk(node):
    """ast.walk，但不进 lambda：lambda 里的调用此刻并没有执行。"""
    todo = [node]
    while todo:
        x = todo.pop()
        yield x
        todo.extend(c for c in ast.iter_child_nodes(x) if not isinstance(c, ast.Lambda))


def expr_kind(node):
    """一个表达式里出现的 Playwright 调用归成一类，优先级 wait > act > js > sleep。"""
    kinds = {call_kind(c) for c in _walk(node) if isinstance(c, ast.Call)} - {None}
    for k in ("wait", "act", "js", "sleep"):
        if k in kinds:
            return k
    return None


def refs_records(node):
    for x in _walk(node):
        if isinstance(x, ast.Name) and x.id in RECORD_NAMES:
            return True
        if isinstance(x, ast.Attribute) and x.attr in RECORD_ATTRS:
            return True
    return False


def _targets(st):
    out = set()
    for t in st.targets:
        for x in ast.walk(t):
            if isinstance(x, ast.Name):
                out.add(x.id)
    return out


def _names(node):
    return {x.id for x in ast.walk(node) if isinstance(x, ast.Name)}


def stmt_kind(st):
    """往前找时这条语句算什么：'skip'（不调 Playwright 的 assert / 赋值，继续往前）、'act' / 'sleep'（报）、
    'wait' 或 None（等过了 / 看不清，不报）。"""
    if isinstance(st, ast.Assert):            # assert last_patch(P, n0) == ... 本身就等过了
        return "wait" if expr_kind(st.test) == "wait" else "skip"
    if isinstance(st, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
        if st.value is None:
            return "skip"
        k = expr_kind(st.value)
        if k == "js":                       # r = P.js(...)：拿返回值用的是查询（返回 Promise 的会等到 fetch 回来），停下不报
            return None
        return k or "skip"
    if isinstance(st, ast.Expr) and isinstance(st.value, ast.Call):
        k = call_kind(st.value) or expr_kind(st.value)   # helper(P.p.click(...)) 这种少见写法按里面的算
        return "act" if k == "js" else k
    return None


def _is_reader(blk, i):
    """blk[i] 是否「读调用记录并拿去断言」。断言自己先调了等待 helper 的（assert called(P, x) and y not in P.calls）不算。"""
    st = blk[i]
    if isinstance(st, ast.Assert):
        return refs_records(st.test) and expr_kind(st.test) != "wait"
    if isinstance(st, ast.Assign) and not isinstance(st.value, ast.Lambda) and refs_records(st.value):
        tg = _targets(st)
        return any(isinstance(s, ast.Assert) and tg & _names(s.test) for s in blk[i + 1:])
    return False


MSG = {
    "act": "动作之后马上读调用记录：路由桩可能还没处理请求 → 用 wait_until(...) 等条件，证明「没发」用 quiet(...)",
    "sleep": "固定 wait_for_timeout 之后断言调用记录 → 肯定会发的用 wait_until(...)，证明「没发」/防抖后计数用 quiet(page, ms, why)",
}


def scan_source(src, filename="<src>"):
    """返回 [(lineno, kind, message)]。"""
    tree = ast.parse(src, filename=filename)
    hits = []
    for node in ast.walk(tree):
        for field in ("body", "orelse", "finalbody", "handlers"):
            blk = getattr(node, field, None)
            if not isinstance(blk, list) or not blk or not isinstance(blk[0], ast.stmt):
                continue
            reported = set()                 # 同一个动作只报一次
            for i in range(len(blk)):
                if not _is_reader(blk, i):
                    continue
                j = i - 1
                while j >= 0 and stmt_kind(blk[j]) == "skip":
                    j -= 1
                if j < 0 or j in reported:
                    continue
                k = stmt_kind(blk[j])
                if k in ("act", "sleep"):
                    reported.add(j)
                    hits.append((blk[i].lineno, k, MSG[k]))
    hits.sort()
    return hits


def scan_file(path):
    with open(path, encoding="utf-8") as f:
        src = f.read()
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        return scan_source(src, path)


def default_files():
    out = []
    for g in DEFAULT_GLOBS:
        out += sorted(glob.glob(os.path.join(ROOT, g)))
    return out


def findings(paths=None):
    out = []
    for p in paths or default_files():
        rel = os.path.relpath(p, ROOT) if os.path.isabs(p) else p
        for line, _k, msg in scan_file(p):
            out.append(f"{rel}:{line}: {msg}")
    return out


def main(argv):
    only_list = "--list" in argv
    paths = [a for a in argv if a != "--list"]
    out = findings(paths or None)
    for line in out:
        print(line)
    if only_list:
        print(f"共 {len(out)} 处")
        return 0
    return 1 if out else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
