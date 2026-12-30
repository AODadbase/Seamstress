"""U8 外壳的浏览器测试：设置 › 我的预设（H.1）、设置 › 高级 › 危险操作（gate P9 裁定 2，发布阻塞）、确认框、顶栏逐级收起。

真实 seamstress/ui/index.html；/api/** 用 tests/fixtures/ui 的夹具（preset_* / reset 由 P9-fix 交付）。
"""
import copy
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_party_page as T  # noqa: E402
from ui_wait import quiet, wait_until  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")

DIFF9 = copy.deepcopy(T.fx("preset_diff.ok"))
DIFF9["data"]["changes"] += [{"area": "general", "key": "beat_sync", "now": True, "preset": False},
                             {"area": "general", "key": "overlay_opacity", "now": 0.85, "preset": 0.6}]
DIFF9["data"]["count"] = 9
SAME = {"ok": True, "data": {"changes": [], "count": 0}}
# 顶栏压力：客户端 / 阶段 / 对局都亮、组队芯片、战报频道名、很长的歌名
STRESS = """() => {
  // UI 刷新 2.2：客户端 / 阶段 / 对局 合成一个状态芯片（#c-phase：灯 = 客户端，字 = 阶段）；组排芯片搬到组排页标题行
  document.querySelector('#c-phase').classList.add('on', 'game');
  document.querySelector('#phase').textContent = phaseName('ChampSelect');
  document.querySelector('#c-party').classList.add('show'); document.querySelector('#party-l').textContent = t('party_chip') + ' · Leader · 4';
  document.querySelector('#c-dc').classList.add('on'); document.querySelector('#dc-l').textContent = t('dc_chip_on', {x: 'Friday squad'});
}"""


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.terminate()


def page(env, w=1440, h=900, lang="zh", motion="full", dpr=1, init=None, **stub):
    b, port = env
    st = {"preset_list": T.fx("preset_list.one"), "preset_diff": T.fx("preset_diff.ok"), "preset_apply": T.fx("preset_apply.ok"),
          "preset_undo": T.fx("preset_undo.ok"), "preset_save": T.fx("preset_save.ok"), "preset_rename": T.fx("preset_rename.ok"),
          "preset_delete": T.fx("preset_delete.ok"), "reset": T.fx("reset.ok"), "library": {"ok": True, "data": {"songs": {}, "playlists": {}, "scenes": {}}}}
    st.update(stub)
    P = E.Page(b, port, None, w=w, h=h, lang=lang, motion=motion, stub=st, dpr=dpr, init=init)
    P.dialogs = []
    P.p.on("dialog", lambda d: (P.dialogs.append(d.message), d.dismiss()))      # 原生 confirm / prompt 一个都不许出现
    return P


def names(P):
    return [c[0] for c in P.calls]


def open_sec(P, sec):
    P.js(f"() => openSettings('{sec}')")
    P.p.wait_for_selector("#settings.on")
    if sec == "general":
        P.p.wait_for_function("() => document.querySelector('#setbody .pset .pset-list') && SHELL.PRESET.ready")
        P.js("() => SHELL.PRESET.ready")


def ask(P):
    P.p.wait_for_selector(".modal.ask.on")
    return P.js("""() => { const m = document.querySelector('.modal.ask'); return {role: m.getAttribute('role'), title: m.querySelector('#ask-h').textContent,
        text: (m.querySelector('#ask-p') || {}).textContent || '', go: m.querySelector('.ft .btn:last-child').textContent,
        goCls: m.querySelector('.ft .btn:last-child').className, focus: document.activeElement.textContent,
        lines: [...m.querySelectorAll('.ask-diff li')].map(li => li.innerText.replace(/\\s+/g, ' ').trim())}; }""")


def toast_text(P):
    return P.js("() => document.querySelector('#toast').innerText")


# ---------------- 危险操作：恢复出厂（发布阻塞） ----------------
@pytest.mark.parametrize("lang", ["zh", "en"])
def test_factory_reset_lives_at_bottom_of_advanced(env, lang):
    P = page(env, lang=lang)
    # 主屏 / 页脚没有"恢复赛事预设"
    assert P.js("() => document.querySelectorAll('[onclick*=resetAll], [data-i18n=reset_presets]').length") == 0
    open_sec(P, "adv")
    r = P.js("""() => { const z = document.querySelector('#setbody .dz'), sec = z.parentElement;
        return {last: sec.lastElementChild === z, cls: z.querySelector('#dz-reset').className, label: z.querySelector('.lb b').textContent,
                head: z.querySelector('h4').textContent}; }""")
    assert r["last"] and "danger" in r["cls"] and "fill" not in r["cls"]
    assert r["label"] == {"zh": "恢复出厂配乐预设", "en": "Restore factory music presets"}[lang]
    P.close()


def test_factory_reset_confirm_esc_cancels_then_reset_and_undo(env):
    P = page(env)
    open_sec(P, "adv")
    P.p.click("#dz-reset")
    a = ask(P)
    assert a["role"] == "alertdialog" and a["go"] == "恢复出厂" and a["focus"] == "取消"
    assert "歌曲库和自建歌单保留" in a["text"] and "danger" in a["goCls"]
    P.p.keyboard.press("Escape")                                   # Esc = 取消，设置页还开着
    P.p.wait_for_selector(".modal.ask", state="detached")
    assert "reset" not in names(P) and P.js("() => document.querySelector('#settings').classList.contains('on')")
    P.p.click("#dz-reset")
    ask(P)
    n_mom = names(P).count("moments")
    P.p.click(".modal.ask .ft .btn:last-child")
    P.p.wait_for_selector("#toast .toast-act")
    assert "reset" in names(P) and names(P).count("moments") > n_mom      # 恢复后重新读取场景
    assert "已恢复出厂配乐预设" in toast_text(P)
    n_mom = names(P).count("moments")
    P.p.click("#toast .toast-act")
    P.p.wait_for_function("() => document.querySelector('#toast').innerText.includes('已撤销')")
    undo = [a for n, a in P.calls if n == "preset_undo"]
    assert undo == [{"undo": "u_1733300001"}] and names(P).count("moments") > n_mom
    assert P.dialogs == []
    P.close()


def test_factory_reset_undo_expired_is_not_an_error(env):
    P = page(env, preset_undo=T.fx("preset_undo.unknown"))
    open_sec(P, "adv")
    P.p.click("#dz-reset"); ask(P)
    P.p.click(".modal.ask .ft .btn:last-child")
    P.p.wait_for_selector("#toast .toast-act")
    P.p.click("#toast .toast-act")
    P.p.wait_for_function("() => document.querySelector('#toast').innerText.includes('撤销已失效')")
    assert not P.js("() => document.querySelector('#toast').classList.contains('err')")
    P.close()


def test_undo_cloth_stays_five_seconds_with_a_shrinking_thread(env):
    """撤销布片从按钮出现起一共 5 秒（缝上去的时间也算在内，和后端 5 秒窗口对齐，发布阻塞 B1）；线长 = 剩余时间。"""
    P = page(env)
    open_sec(P, "adv")
    P.p.click("#dz-reset"); ask(P)
    P.p.click(".modal.ask .ft .btn:last-child")
    P.p.wait_for_selector("#toast .toast-act")
    t0 = P.js("() => performance.now()")
    P.p.wait_for_selector("#toast .ttl")                            # 布片缝上（--d-cloth）+ 四周缝线（--d-seam）之后才出现
    sx = "() => [new DOMMatrix(getComputedStyle(document.querySelector('#toast .ttl')).transform).a, performance.now()]"
    a, ta = P.js(sx); P.p.wait_for_timeout(1500); b, tb = P.js(sx)
    for k, tt in ((a, ta), (b, tb)):                                 # 线长 ≈ 剩余 / 5 秒
        assert abs(k - (1 - (tt - t0) / 5000)) < 0.1, (k, tt - t0)
    assert a < 0.95 and b < a                                       # 下限取决于截取时刻（机器负载），由上面的线性关系覆盖
    P.p.wait_for_function("() => !document.querySelector('#toast .toast-act')", timeout=4500)
    assert 4700 < P.js("() => performance.now()") - t0 < 5600
    P.close()


@pytest.mark.parametrize("motion", ["full", "lite", "off"])
def test_expired_undo_button_is_gone_not_just_invisible(env, motion):
    """发布阻塞 B1：布条过期后"撤销"按钮从 DOM 拆掉——原位置点不到、Tab 到不了、点下去也不会发 preset_undo。"""
    P = page(env, w=960, h=680, lang="en", motion=motion)
    open_sec(P, "adv")
    P.p.click("#dz-reset"); ask(P)
    P.p.click(".modal.ask .ft .btn:last-child")
    P.p.wait_for_selector("#toast .toast-act")
    P.p.keyboard.press("Escape")
    P.p.wait_for_timeout(600)
    r = P.js("() => { const r = document.querySelector('#toast .toast-act').getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; }")
    P.p.wait_for_timeout(5600)
    st = P.js("""([x, y]) => { const e = document.elementFromPoint(x, y);
        return {btn: document.querySelectorAll('.toast-act').length, hit: !!(e && e.closest('.toast-act'))}; }""", r)
    assert st == {"btn": 0, "hit": False}, st
    P.js("() => document.activeElement && document.activeElement.blur()")
    for _ in range(40):
        P.p.keyboard.press("Tab")
        assert not P.js("() => !!document.activeElement.closest('#toast')")
    P.p.mouse.click(*r)
    P.p.wait_for_timeout(400)
    assert "preset_undo" not in names(P)
    P.close()


def test_undo_button_is_removed_once_clicked(env):
    P = page(env, motion="off")
    open_sec(P, "adv")
    P.p.click("#dz-reset"); ask(P)
    P.p.click(".modal.ask .ft .btn:last-child")
    P.p.wait_for_selector("#toast .toast-act")
    P.js("() => { const b = document.querySelector('#toast .toast-act'); b.click(); b.click(); }")
    P.p.wait_for_function("() => document.querySelector('#toast').innerText.includes('已撤销')")
    assert names(P).count("preset_undo") == 1
    P.close()


# ---------------- 我的预设（H.1） ----------------
@pytest.mark.parametrize("which,rows,save_ok", [("preset_list.empty", 0, True), ("preset_list.one", 1, True), ("preset_list.full", 5, False)])
def test_preset_card_states(env, which, rows, save_ok):
    P = page(env, preset_list=T.fx(which))
    open_sec(P, "general")
    r = P.js("""() => { const c = document.querySelector('#setbody .pset');
        return {rows: c.querySelectorAll('.pset-row').length, empty: !!c.querySelector('.pset-empty'), n: c.querySelector('.pset-n').textContent,
                save: !c.querySelector('.pset-hd .btn').disabled}; }""")
    assert r["rows"] == rows and r["empty"] == (rows == 0) and r["n"] == f"{rows} / 5" and r["save"] == save_ok
    P.close()


def test_preset_same_as_now_is_marked_in_use(env):
    P = page(env, preset_diff=SAME)
    open_sec(P, "general")
    r = P.js("""() => { const row = document.querySelector('.pset-row'), b = getComputedStyle(row.querySelector('.lb b'));
        return [row.classList.contains('cur'), row.querySelector('.btn').disabled, b.backgroundImage, b.backgroundSize]; }""")
    assert r[0] and r[1] and "123, 164, 240" in r[2] and "3px" in r[2] and r[3] == "5.4px 1.4px"     # --gwen 平针 3 / 2.4 = 正在生效（G.5）
    P.close()


def test_apply_lists_at_most_seven_changes_in_plain_words_then_undo(env):
    P = page(env, preset_diff=DIFF9)
    open_sec(P, "general")
    P.p.click(".pset-row .btn")
    a = ask(P)
    assert a["title"] == "回退到「我的预设」？" and a["go"] == "回退" and a["focus"] == "取消" and a["role"] == "dialog"
    assert len(a["lines"]) == 8 and a["lines"][-1] == "等 2 项"
    assert a["lines"][0] == "本地音乐音量 60% → 80%"
    assert "五杀 · 启用 关 → 开" in a["lines"] and "第一滴血 · 冷却 30 秒 → 60 秒" in a["lines"]
    P.p.click(".modal.ask .ft .btn:last-child")
    P.p.wait_for_selector("#toast .toast-act")
    assert ("preset_apply", {"id": "p1"}) in P.calls
    assert "2 首歌 / 歌单已不在歌曲库" in toast_text(P)
    P.p.click("#toast .toast-act")
    P.p.wait_for_function("() => document.querySelector('#toast').innerText.includes('已撤销')")
    assert ("preset_undo", {"undo": "u_1733300000"}) in P.calls and P.dialogs == []
    P.close()


def test_unsaved_changes_are_saved_first(env):
    # 2.2 fix（REVIEW-1 建议 3）：设置页自动保存，不再弹"有未保存的修改"——还在防抖里的改动先落盘，再问名字
    P = page(env)
    open_sec(P, "general")
    P.js("() => FLOW.setG('motion_level', 'lite')")                # 改了，600ms 防抖还没到
    P.p.click(".pset-hd .btn")
    P.p.wait_for_selector(".modal.ask .ask-in")
    assert P.js("() => document.activeElement.classList.contains('ask-in')")
    assert P.js("() => document.querySelector('.ask-in').value") == "我的预设 2"     # 默认名不和已有的重名
    P.p.fill(".ask-in", "")
    P.p.keyboard.press("Enter")
    assert P.js("() => document.querySelector('.ask-err').textContent") == "名字不能为空，也不能超过 20 字"
    P.p.fill(".ask-in", "排位")
    P.p.keyboard.press("Enter")
    P.p.wait_for_function("() => document.querySelector('#toast').innerText.includes('已保存为我的预设')")
    order = [n for n in names(P) if n in ("settings_patch", "preset_save")]
    assert order == ["settings_patch", "preset_save"] and ("settings_patch", {"path": "general.motion_level", "value": "lite"}) in P.calls and ("preset_save", {"name": "排位"}) in P.calls
    P.close()


def test_more_menu_rename_and_delete(env):
    P = page(env)
    open_sec(P, "general")
    P.p.click(".pset-more")
    assert P.js("() => [...document.querySelectorAll('.pset-menu [role=menuitem]')].map(b => b.textContent)") == ["重命名", "用当前设置覆盖", "删除"]
    assert P.js("() => document.activeElement.textContent") == "重命名"
    P.p.keyboard.press("Escape")                                    # Esc 先关菜单，不关设置页
    assert P.js("() => [!!document.querySelector('.pset-menu'), document.querySelector('#settings').classList.contains('on'), document.activeElement.className]") == [False, True, "pset-more"]
    P.p.click(".pset-more"); P.p.click(".pset-menu [role=menuitem]:nth-child(1)")
    ask(P)
    P.p.fill(".ask-in", "大乱斗")
    P.p.click(".modal.ask .ft .btn:last-child")
    P.p.wait_for_function("() => window.__calls_done || true")
    wait_until(P.p, lambda: ("preset_rename", {"id": "p1", "name": "大乱斗"}) in P.calls)
    assert ("preset_rename", {"id": "p1", "name": "大乱斗"}) in P.calls
    # 原来的固定 300ms 也顺带等了重命名框退场；去掉后要显式等它关掉，否则下一个 ask() 读到的还是正在退场的重命名框（role=dialog）
    P.p.wait_for_function("() => !document.querySelector('.modal.ask.on')")
    P.p.click(".pset-more"); P.p.click(".pset-menu [role=menuitem]:nth-child(3)")
    a = ask(P)
    assert a["role"] == "alertdialog" and a["go"] == "删除" and a["focus"] == "取消"
    P.p.click(".modal.ask .ft .btn:last-child")
    quiet(P.p, 900, "删除走自己的确认框：之后不该再弹原生对话框")
    wait_until(P.p, lambda: ("preset_delete", {"id": "p1"}) in P.calls)
    assert ("preset_delete", {"id": "p1"}) in P.calls and P.dialogs == []
    P.close()


def test_ask_traps_focus(env):
    P = page(env)
    P.js("() => { ASK({title: 'x', text: 'y', go: 'go'}); }")
    ask(P)
    seen = []
    for _ in range(4):
        P.p.keyboard.press("Tab"); seen.append(P.js("() => document.activeElement.textContent"))
    assert seen == ["go", "取消", "go", "取消"]
    P.close()


@pytest.mark.parametrize("motion", ["lite", "off"])
def test_ask_lite_is_opacity_only_and_off_is_instant(env, motion):
    P = page(env, motion=motion)
    P.js("() => { window.__moManual = true; ASK({title: 'x', text: 'y', go: 'go'}); }")
    props = set(P.js("() => [...new Set(document.querySelector('.modal.ask').getAnimations({subtree: true}).flatMap(a => a.effect.getKeyframes().flatMap(k => Object.keys(k).filter(x => !['offset', 'easing', 'composite', 'computedOffset'].includes(x)))))]"))
    if motion == "lite":                                            # 只有透明度（加上焦点环这类颜色过渡），没有位移 / 缩放
        assert "opacity" in props and props <= {"opacity", "outlineColor", "color", "backgroundColor", "borderColor"}, props
    else:
        assert props == set(), props
    P.close()


def test_no_native_dialogs_left_in_ui():
    root = os.path.join(E.UI)
    src = "".join(open(os.path.join(root, f), encoding="utf-8").read() for f in os.listdir(root) if f.endswith((".js", ".html")))
    import re
    assert not re.search(r"(?<![\w.])(confirm|prompt|alert)\(", src)


# ---------------- 新设置开关（SHELL_KEYS set_*） ----------------
def test_new_202_switches_are_in_settings(env):
    P = page(env)
    open_sec(P, "party")
    txt = P.js("() => document.querySelector('#setbody').innerText")
    for k in ("组排时开启押注", "借款前先问我", "向队友公开我的 SS币余额", "赛后自动展开组排战报"):
        assert k in txt
    open_sec(P, "report")
    txt = P.js("() => document.querySelector('#setbody').innerText")
    for k in ("战报附图片", "战报包含 SS币结算", "战报包含名人堂称号", "战报带每人短评", "整卡版式"):
        assert k in txt
    P.close()


# ---------------- 顶栏（960 溢出，U3 起；N11；英文"战报 关"） ----------------
@pytest.mark.parametrize("w,lang", [(960, "zh"), (960, "en"), (1440, "zh"), (1440, "en"), (1100, "en")])
def test_header_never_overflows(env, w, lang):
    P = page(env, w=w, h=640 if w == 960 else 900, lang=lang)
    for stress in (False, True):
        if stress:
            P.js(STRESS)
        P.p.wait_for_timeout(150)
        r = P.js("""() => { const hd = document.querySelector('header'), v = document.querySelector('#hdr-sw').getBoundingClientRect();
            return {sw: document.documentElement.scrollWidth, hsw: hd.scrollWidth, hcw: hd.clientWidth, right: v.right,
                    np: !!document.querySelector('#np'),
                    sw_label: document.querySelector('#hdr-sw').getAttribute('aria-label')}; }""")
        assert r["sw"] == w and r["hsw"] <= r["hcw"] + 1, (stress, r)
        assert r["right"] <= w and not r["np"], (stress, r)     # 2.2.x：顶栏"正在播放"胶囊已删（主角条 #mstrip 是唯一的播放控件）
        assert r["sw_label"] == {"zh": "针织成就", "en": "Stitchwork"}[lang]
    if lang == "en":
        assert "战报" not in P.js("() => document.querySelector('header').innerText")
    P.close()


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_lights_only_chips_show_full_text_on_hover_and_focus(env, lang):
    """发布阻塞 B2：960 宽四个芯片全亮 → 只剩灯（data-chips = dot）。每个芯片的全文和开 / 关状态：aria-label、title（悬停）、
    悬停和键盘聚焦时可见的提示（data-tip）；战报芯片 = 状态 + 频道名（title 再换行接用法）；纯状态芯片有 role、能 Tab 到。"""
    P = page(env, w=960, h=640, lang=lang)
    P.js(STRESS)
    # N1：顶栏切换器删除后，960 加压只到 5 档；补一块占位把顶栏压到 6 档，"只留灯"的提示仍然要测到。
    # 2.2.x 顶栏"正在播放"胶囊（≈ 380px）也删了：占位 = 140（原切换器）+ 380
    P.js("() => { const i = document.createElement('i'); i.style.cssText = 'flex:none;width:520px'; document.querySelector('header .brand').after(i); }")
    P.p.wait_for_timeout(200)
    assert P.js("() => document.querySelector('header').dataset.chips") == "dot"      # WS2：芯片整组只留灯
    want = {"zh": {"c-phase": "客户端 · " + P.js("() => phaseName('ChampSelect')"), "c-dc": "战报 · Friday squad"},
            "en": {"c-phase": "Client · " + P.js("() => phaseName('ChampSelect')"), "c-dc": "Report · Friday squad"}}[lang]
    assert P.js("() => !document.querySelector('header #c-lcu, header #c-game, header #c-party')")      # 合并 / 搬走了
    tip = P.js("() => t('dc_chip_tip')")
    info = P.js("""ids => Object.fromEntries(ids.map(id => { const c = document.getElementById(id), s = c.querySelector('span:not(.dot)');
        return [id, {aria: c.getAttribute('aria-label'), title: c.title, tip: c.dataset.tip, role: c.getAttribute('role') || c.tagName,
                     tab: c.tabIndex, textW: s.getBoundingClientRect().width}]; }))""", list(want))
    for cid, txt in want.items():
        i = info[cid]
        assert i["aria"] == txt and i["tip"] == txt and i["tab"] == 0 and i["textW"] <= 1, (cid, i)     # 文字确实收起了
        assert i["title"] == (txt + "\n" + tip if cid == "c-dc" else txt), (cid, i)
        assert i["role"] in ("img", "BUTTON"), (cid, i)
    after = "id => { const c = getComputedStyle(document.getElementById(id), '::after'); return [c.content, c.display, c.opacity]; }"
    for cid, txt in want.items():                                     # 悬停：提示里是全文
        P.p.hover("#" + cid)
        assert P.js(after, cid)[0] == '"' + txt + '"', cid
    P.p.mouse.move(5, 600)
    assert P.js(after, "c-dc")[0] == "none"
    P.js("() => document.activeElement && document.activeElement.blur()")
    seen = {}
    for _ in range(30):                                               # 键盘：Tab 到每个芯片，聚焦时提示可见
        P.p.keyboard.press("Tab")
        cid = P.js("() => document.activeElement.id")
        if cid in want:
            seen[cid] = P.js(after, cid)[0]
    assert seen == {cid: '"' + txt + '"' for cid, txt in want.items()}, seen
    # 关掉战报：状态跟着变
    P.js("() => { document.querySelector('#c-dc').classList.remove('on'); document.querySelector('#dc-l').textContent = t('dc_chip_off'); }")
    P.p.wait_for_timeout(100)
    off = P.js("() => t('dc_chip_off')")
    assert P.js("() => [document.querySelector('#c-dc').getAttribute('aria-label'), document.querySelector('#c-dc').title]") == [off, off + "\n" + tip]
    P.close()


@pytest.mark.parametrize("lang", ["zh", "en", "es", "ja", "ko"])
def test_fresh_install_960_idle_keeps_the_brand_wordmark(env, lang):
    """发布备注 1：全新安装（币胶囊 1,240 + 客户端未连接）960 空闲：最多停在 5 档（整组只留灯），品牌字还在；
    "未连接"阶段芯片和客户端灯重复，收起；战报关着只留灯，提示 / aria-label 里有全文。"""
    st = copy.deepcopy(T.fx("state.idle")); st["data"].update(lcu=False, phase="None", game=False, party={"enabled": False})
    P = page(env, w=960, h=640, lang=lang, state=st, coins=T.fx("coins.normal"))
    P.p.wait_for_function("() => document.querySelector('#pt-cap') && document.querySelector('#pt-cap').getBoundingClientRect().width > 40")
    P.p.wait_for_timeout(300)
    r = P.js("""() => { const hd = document.querySelector('header'), vis = s => { const e = document.querySelector(s); return !!e && e.getBoundingClientRect().width > 1; };
        return {fit: +hd.dataset.fit, brand: vis('.brand h1'), phase: vis('#c-phase'), over: hd.scrollWidth - hd.clientWidth,
                dc: document.querySelector('#c-dc').getAttribute('aria-label'), off: t('dc_chip_off'), lcu: document.querySelector('#c-phase').getAttribute('aria-label'), nocl: t('chip_no_client')}; }""")
    assert r["fit"] <= 5 and r["brand"]                                    # R203：档位重排（品牌字收字距 3 档挪到芯片收起之前），5 = 整组只留灯 and not r["phase"] and r["over"] <= 0, r
    assert r["dc"] == r["off"] and r["lcu"] == r["nocl"], r          # 合并后的状态芯片：没连客户端 = "未连接客户端"
    P.close()


def test_wide_header_status_chips_are_not_tab_stops(env):
    P = page(env, w=1440, lang="zh")
    assert P.js("() => ['c-phase'].map(id => document.getElementById(id).hasAttribute('tabindex'))") == [False]
    P.close()


def test_header_wide_keeps_everything(env):
    P = page(env, w=1440, lang="zh")
    assert P.js("() => document.querySelector('header').dataset.fit") == "0"
    P.close()



# ---------------- 设置 › 战报 › 自己的机器人（2.2 flow：只要一个 Token） ----------------
@pytest.mark.parametrize("lang", ["zh", "en"])
def test_discord_bot_settings(env, lang):
    """2.2 flow 新设计（详见 tests/ui/test_flow_ui.py）：三张卡里选"自己的机器人" → 只填 Token → 连接（discord_setup，中转查应用、
    列服务器 / 频道）→ 只有一个频道时自动选上 → "发一条试试"（discord_bot_test 带 discord_mode / relay）。
    旧的 App ID / Public Key / 频道 ID 输入框、复制交互端点地址、6 步指南都没有了。"""
    guild = {"id": "111122223333444455", "name": "Friday Squad", "channels": [{"id": "234567890123456789", "name": "post-game"}]}
    P = page(env, lang=lang,
             settings_patch=lambda a: {"ok": True, "data": P.S},
             discord_setup={"ok": True, "data": {"ok": True, "app_id": "600000000000000001", "bot_name": "Needle", "endpoint_set": True,
                                                 "guilds": [guild]}},
             discord_bot_links={"ok": True, "data": {"invite": "https://discord.com/oauth2/authorize?client_id=1&scope=bot&permissions=52224",
                                                     "endpoint": "https://r.example.workers.dev/discord/interactions", "perms": 52224}},
             discord_bot_test={"ok": True, "data": {"ok": False, "error": "bad_token"}})
    P.S["official_relay"] = ""
    P.S["general"].update({"relay_mode": "custom", "party_relay": "https://r.example.workers.dev", "discord_mode": "webhook",
                           "discord_hooks": [], "discord_report": True, "discord_bot_token": "", "discord_channel_id": ""})
    open_sec(P, "report")
    P.p.click("#setbody .fx-opt[data-m=bot]")
    P.p.wait_for_selector("#setbody .fx-botbox .fx-tok input")
    r = P.js("""() => ({txt: document.querySelector('#setbody').innerText,
                      pw: [...document.querySelectorAll('#setbody input[type=password]')].filter(i => i.getClientRects().length).length,   // R214：经典版里隐藏的 AI 密钥框不算
                      steps: [...document.querySelectorAll('#setbody .guide ol li')].map(li => li.textContent)})""")
    zh = lang == "zh"
    assert ("机器人 Token" if zh else "Bot token") in r["txt"]
    for gone in ("Application ID", "Public Key", "Public key", "频道 ID", "Channel ID", "复制交互端点地址", "Copy interactions URL"):
        assert gone not in r["txt"], gone
    assert r["pw"] == 1                                    # 只有一个 token 框，且不明文显示
    assert not any("Interactions Endpoint" in s or "Developer Portal ›" in s for s in r["steps"])     # 旧的 6 步指南没了
    P.p.fill("#setbody .fx-tok input", "M" * 72)
    P.p.click("#setbody .fx-tok .btn")
    P.p.wait_for_selector("#setbody .fx-botbox select")
    assert [a for n, a in P.calls if n == "discord_setup"] == [{"token": "M" * 72}]
    assert P.js("() => document.querySelector('#setbody .fx-botbox select').value") == "234567890123456789"   # 唯一的频道自动选上
    P.p.get_by_role("button", name="发一条试试" if zh else "Send a test").click()
    want = "没发出去：Token 不对" if zh else "Didn't send: That token doesn't work"
    P.p.wait_for_function("w => document.body.innerText.includes(w)", arg=want)
    sent = [a for n, a in P.calls if n == "discord_bot_test"][-1]
    assert sent["discord_mode"] == "bot" and sent["discord_bot_token"] == "M" * 72 and sent["relay"] == "https://r.example.workers.dev"
    assert sent["discord_channel_id"] == "234567890123456789"
    assert not P.dialogs
    P.close()


def test_coin_cap_swallowtail_is_derived_from_notch_and_height(env):
    """review r1 #5/6：币胶囊燕尾的 ::after 内缩顶点不写魔数（原 .72px / 8.15px），由 --cap-notch / --cap-half / --cap-k 推出；
    --cap-k 必须等于斜边法线内缩 1px 的水平位移 √(notch² + half²) / half；高度 = 2 × --cap-half；两层 clip-path 都有效（不是 none）。"""
    import math
    P = page(env, w=1440, h=900, coins=T.fx("coins.normal"))
    P.p.wait_for_function("() => document.querySelector('#pt-cap .coin-cap')")
    r = P.js("""() => { const c = document.querySelector('#pt-cap .coin-cap'), cs = getComputedStyle(c), v = k => +cs.getPropertyValue(k);
        const probe = w => { const e = document.createElement('i'); e.style.cssText = `position:absolute;visibility:hidden;width:calc(${w} * 100px)`; c.append(e);
          const x = e.getBoundingClientRect().width / 100; e.remove(); return x; };
        return {n: v('--cap-notch'), h: v('--cap-half'), k: v('--cap-k'), height: c.getBoundingClientRect().height,
                top: probe('(var(--cap-k) + var(--cap-notch) / var(--cap-half) - 1)'), tip: probe('(var(--cap-notch) + var(--cap-k) - 1)'),
                before: getComputedStyle(c, '::before').clipPath, after: getComputedStyle(c, '::after').clipPath}; }""")
    assert abs(r["k"] - math.hypot(r["n"], r["h"]) / r["h"]) < 1e-3, r
    assert r["height"] == 2 * r["h"] == 28, r
    assert abs(r["top"] - .723) < .01 and abs(r["tip"] - 8.152) < .01, r      # 与 400b4f5 的实测几何一致
    assert r["before"].startswith("polygon(") and r["after"].startswith("polygon("), r
    P.close()
