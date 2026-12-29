"""flow simplify（CONTRACT §3）：设置自动保存、组排同步的中转（官方 / 自己的 3 步）、战报发送方式三张卡（Webhook / 官方机器人 /
自己的机器人）、剪贴板识别、首次向导最后一页、歌单托盘（plbasket.js）。

真实 index.html；接口按契约 §2 的格式打桩（tests/flow_tester/fx_env.py），后端还没合进来也能跑。"""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "flow_tester"))
import fx_env as F  # noqa: E402
import test_shell as TS  # noqa: E402
from ui_wait import quiet, wait_until  # noqa: E402

pytest.importorskip("playwright.sync_api")
env = TS.env


def calls(P, name):
    return [a for n, a in P.calls if n == name]


def saved(P):
    P.p.wait_for_function("() => document.querySelector('#fx-saved').dataset.s === 'saved'", timeout=5000)


def wait_patch(P, path, value=None, tries=50):
    def got():
        g = [a for a in calls(P, "settings_patch") if a["path"] == path]
        return g if g and (value is None or g[-1]["value"] == value) else []
    return wait_until(P.p, got, timeout=tries * 100, step=100)


# ---------------- 自动保存 ----------------
def test_autosave_patches_one_key_after_debounce_and_shows_saved(env):
    P = F.page(env)
    TS.open_sec(P, "party")
    assert not P.js("() => !!document.querySelector('#settings .ft .btn.fill')")      # 底部"保存"按钮没了
    P.js("() => { draft.general.bets_enabled = true; }")
    quiet(P.p, 300, "600ms 防抖内不该发 settings_patch")
    assert calls(P, "settings_patch") == []                                         # 600ms 防抖
    saved(P)
    assert calls(P, "settings_patch") == [{"path": "general.bets_enabled", "value": True}]
    assert calls(P, "settings_save") == []
    # 改一个 Webhook 的名字（数组里的对象）也能存：整条 discord_hooks 作为一个键
    P.S["general"]["discord_hooks"] = [{"name": "A", "url": "https://discord.com/api/webhooks/1/x"}]
    TS.open_sec(P, "report")
    P.p.fill("#setbody .hookrow .field.nm", "Friday")
    hp = wait_patch(P, "general.discord_hooks")
    assert hp and hp[-1]["value"][0]["name"] == "Friday"
    assert not P.dialogs and not P.errs
    P.close()


def test_autosave_falls_back_to_settings_save_on_old_backend(env):
    P = F.page(env, settings_patch={"ok": False, "error": "'settings_patch'"})
    TS.open_sec(P, "party")
    P.js("() => { draft.general.loan_confirm = false; }")
    saved(P)
    assert {"general": {"loan_confirm": False}} in calls(P, "settings_save")
    P.close()


def test_autosave_error_says_not_saved_and_retries(env):
    P = F.page(env, settings_patch={"ok": False, "error": "disk_full"})
    TS.open_sec(P, "party")
    P.js("() => { draft.general.debrief_auto = false; }")
    P.p.wait_for_function("() => document.querySelector('#fx-saved').dataset.s === 'error'", timeout=5000)
    assert P.js("() => document.querySelector('#fx-saved').innerText").startswith("没保存上")
    n = len(calls(P, "settings_patch"))
    P.p.click("#fx-saved .fx-link")
    P.p.wait_for_function(f"() => true", timeout=100)
    quiet(P.p, 300, "点一次重试只该重发一次")
    wait_until(P.p, lambda: len(calls(P, "settings_patch")) > n)
    assert len(calls(P, "settings_patch")) == n + 1
    P.close()


def test_close_flushes_pending_change_immediately(env):
    P = F.page(env)
    TS.open_sec(P, "party")
    P.js("() => { draft.general.share_balance = false; closeSettings(); }")
    wait_until(P.p, lambda: {"path": "general.share_balance", "value": False} in calls(P, "settings_patch"))
    assert {"path": "general.share_balance", "value": False} in calls(P, "settings_patch")
    P.close()


# ---------------- 组排同步 › 中转 ----------------
def test_relay_official_is_one_status_line_and_own_relay_is_folded(env):
    P = F.page(env)
    TS.open_sec(P, "party")
    txt = P.js("() => document.querySelector('#setbody .fx-relay').innerText")
    assert "已连接官方中转" in txt and "用自己的中转" in txt and "打开 Cloudflare" not in txt
    P.p.click("#setbody .fx-relay .fx-disc")
    steps = P.js("() => [...document.querySelectorAll('#setbody .fx-step .fx-sb > b')].map(b => b.textContent)")
    assert steps == ["打开 Cloudflare", "创建令牌", "回到这里"]
    assert P.js("() => [...document.querySelectorAll('#setbody .fx-kbd')].map(k => k.textContent)") == ["Continue to summary", "Create Token", "Copy"]
    P.p.click("#setbody .fx-step:nth-child(2) .btn")
    wait_until(P.p, lambda: {"page": "token"} in calls(P, "relay_open"))
    assert {"page": "token"} in calls(P, "relay_open")
    assert P.js("() => document.querySelector('#setbody .fx-s3 .fx-st').dataset.k") == "wait"
    P.close()


def test_relay_without_official_opens_own_steps_and_clipboard_token_deploys(env):
    P = F.page(env, official=False, general={"relay_mode": "custom", "party_relay": ""},
               clip=[{"kind": "cf_token", "value": "t" * 40}])
    TS.open_sec(P, "party")
    assert P.js("() => !!document.querySelector('#setbody .fx-own')")             # 不用点展开
    assert "官方中转暂时不可用" in P.js("() => document.querySelector('#setbody .fx-relay').innerText")
    P.js("() => FLOW.clipPeek()")                                                   # 窗口拿到焦点 → 读剪贴板 → 先问（2.2 fix S7）
    P.p.wait_for_selector("#fx-note.on .fx-link")
    assert "···tttt" in P.js("() => document.querySelector('#fx-note').innerText") and calls(P, "relay_deploy") == []
    P.p.click("#fx-note .fx-link")                                                  # 点"部署"才部署
    P.p.wait_for_selector("#setbody .fx-s3 .fx-st[data-k=ok]")
    assert calls(P, "relay_deploy") == [{"token": "t" * 40}]
    assert wait_patch(P, "general.party_relay", "https://seamstress-relay.george.workers.dev")
    assert P.S["general"]["relay_mode"] == "custom" and P.S["general"]["party_sync"] is True
    P.close()


def test_relay_deploy_error_is_plain_words_with_retry(env):
    P = F.page(env, official=False, general={"relay_mode": "custom"},
               relay_state={"ok": True, "data": {"active": False, "error": "no_account"}})
    P.js("() => FLOW.openRelaySetup({token: 'z'.repeat(40)})")
    P.p.wait_for_selector("#setbody .fx-s3 .fx-st[data-k=err]")
    t = P.js("() => document.querySelector('#setbody .fx-s3').innerText")
    # 2.2 fix S6：令牌看不到账号 → 拿同一个令牌重试没用，主按钮是"重新打开令牌页"
    assert "这个令牌看不到你的账号" in t and "重新打开令牌页" in t and "再部署一次" not in t
    P.close()


def test_open_relay_setup_is_global_for_party_page(env):
    P = F.page(env)
    assert P.js("() => typeof openRelaySetup") == "function"
    P.js("() => openRelaySetup()")
    P.p.wait_for_selector("#settings.on #setbody .fx-own")
    assert P.js("() => curSec") == "party"
    P.close()


# ---------------- 战报 › 发送方式 ----------------
def test_report_three_cards_say_what_you_get_and_need(env):
    P = F.page(env)
    TS.open_sec(P, "report")
    cards = P.js("""() => [...document.querySelectorAll('#setbody .fx-opt')].map(b => ({m: b.dataset.m, on: b.getAttribute('aria-checked'),
        dis: b.disabled, txt: b.innerText}))""")
    assert [c["m"] for c in cards] == ["webhook", "official", "bot"]
    # 2.2 fix（REVIEW-1 建议 1）：没配过、官方可用 → 默认就是官方机器人
    assert [c["on"] for c in cards] == ["false", "true", "false"]
    assert all("得到" in c["txt"] and "需要" in c["txt"] for c in cards)
    assert "推荐" in cards[1]["txt"] and "本机语音播报" in cards[2]["txt"]   # 2026-12-19：官方也有云端语音，自带机器人的卖点是本机语音
    assert P.js("() => document.querySelector('#setbody .fx-opts').getAttribute('role')") == "radiogroup"
    # 方向键切换（单选组）
    P.p.focus("#setbody .fx-opt[data-m=official]")
    P.p.keyboard.press("ArrowDown")
    assert P.js("() => document.activeElement.dataset.m") == "bot"
    saved(P)
    assert {"path": "general.discord_mode", "value": "bot"} in calls(P, "settings_patch")
    P.close()


def test_official_card_is_coming_soon_without_official_relay(env):
    P = F.page(env, official=False)
    TS.open_sec(P, "report")
    o = P.js("() => { const b = document.querySelector('#setbody .fx-opt[data-m=official]'); return {dis: b.disabled, txt: b.innerText}; }")
    assert o["dis"] and "即将推出" in o["txt"]
    P.close()


def test_official_bot_add_poll_then_pick_channel(env):
    P = F.page(env)
    TS.open_sec(P, "report")
    P.p.click("#setbody .fx-opt[data-m=official]")
    P.p.click("#setbody .fx-offbox .btn.fill")
    P.p.wait_for_selector("#setbody .fx-offbox .fx-st[data-k=wait]")
    P.p.wait_for_selector("#setbody .fx-offbox select", timeout=8000)        # 每 1.5s 轮询，第 3 次拿到
    assert len(calls(P, "discord_official_poll")) == 3 and calls(P, "discord_official_poll")[0] == {"verifier": "a" * 64}
    opts = P.js("() => [...document.querySelectorAll('#setbody .fx-offbox select option')].map(o => o.textContent)")
    assert "#post-game" in opts and "已连接 · Friday Squad" in P.js("() => document.querySelector('#setbody .fx-offbox').innerText")
    # 自动选了名字像"综合"的频道（没有系统频道时）
    assert P.js("() => document.querySelector('#setbody .fx-offbox select').value") == "c2"
    P.p.select_option("#setbody .fx-offbox select", "c1")
    assert wait_patch(P, "general.discord_official_channel_name", "post-game")
    paths = {a["path"]: a["value"] for a in calls(P, "settings_patch")}
    assert paths["general.discord_link_key"] == "k" * 64 and paths["general.discord_official_guild_name"] == "Friday Squad"
    assert paths["general.discord_official_channel_id"] == "c1" and paths["general.discord_official_channel_name"] == "post-game"
    assert paths["general.discord_mode"] == "official"
    assert not any(p.startswith("general.discord_channel") for p in paths)          # 自带机器人那套不动（QA-1 #1）
    # 发给管理员：复制带邀请链接的一段话（链接 = 官方中转 /discord/official/start?state=…），然后开始等
    P.p.click("#setbody .fx-offbox .fx-row .btn")        # 换服务器 → 先请中转吊销旧 key
    P.p.wait_for_selector("#setbody .fx-offbox .btn.fill")
    assert calls(P, "discord_official_unlink") == [{}]
    P.p.click("#setbody .fx-offbox .btn.ghost")          # 发给管理员
    P.p.wait_for_selector("#fx-note.on")
    assert P.js("() => document.querySelector('#setbody .fx-offbox .fx-st').dataset.k") == "wait"
    assert calls(P, "discord_official_link") == [{}]
    assert not P.dialogs and not P.errs
    P.close()


def test_own_bot_token_connect_lists_channels_and_keeps_voice_card(env):
    P = F.page(env, general={"discord_mode": "bot"})
    TS.open_sec(P, "report")
    assert P.js("() => [...document.querySelectorAll('#setbody input[type=password]')].filter(i => i.getClientRects().length).length") == 1
    txt = P.js("() => document.querySelector('#setbody').innerText")
    for gone in ("Application ID", "Public Key", "频道 ID", "交互端点"):
        assert gone not in txt                                       # 只要一个 Token
    assert P.js("() => !!document.querySelector('#setbody .vc-seg')")  # 语音播报只在这个模式下
    P.p.fill("#setbody .fx-tok input", "M" * 72)
    P.p.click("#setbody .fx-tok .btn")
    P.p.wait_for_selector("#setbody .fx-botbox select")
    assert calls(P, "discord_setup") == [{"token": "M" * 72}]
    servers = P.js("() => [...document.querySelectorAll('#setbody .fx-botbox select')[0].options].map(o => o.textContent)")
    assert servers == ["Friday Squad", "Rift Tailors"]
    saved(P)
    paths = {a["path"]: a["value"] for a in calls(P, "settings_patch")}
    assert paths["general.discord_bot_token"] == "M" * 72 and paths["general.discord_app_id"] == "1234567890"
    P.close()


@pytest.mark.parametrize("code,want", [("bad_token", "Token 不对"), ("discord_unreachable", "连不上 Discord"), ("weird", "出了点问题（weird）")])
def test_own_bot_errors_are_plain_words(env, code, want):
    P = F.page(env, general={"discord_mode": "bot"}, discord_setup={"ok": True, "data": {"ok": False, "error": code}})
    TS.open_sec(P, "report")
    P.p.fill("#setbody .fx-tok input", "M" * 72)
    P.p.click("#setbody .fx-tok .btn")
    P.p.wait_for_selector("#setbody .fx-botbox .fx-st[data-k=err]")
    assert want in P.js("() => document.querySelector('#setbody .fx-botbox .fx-st[data-k=err]').innerText")
    P.close()


def test_webhook_mode_has_send_to_admin(env):
    P = F.page(env, general={"discord_hooks": [{"name": "A", "url": "https://discord.com/api/webhooks/1/x"}]})   # 配过 Webhook：不会默认切到官方
    TS.open_sec(P, "report")
    assert P.js("() => document.querySelector('#setbody .fx-opt.on').dataset.m") == "webhook"
    P.p.get_by_role("button", name="发给管理员").click()
    P.p.wait_for_selector("#fx-note.on")
    assert "Webhook" in P.js("() => document.querySelector('#fx-note').innerText")
    P.close()


# ---------------- 剪贴板 ----------------
def test_clipboard_relay_offers_join_and_patches(env):
    P = F.page(env, clip=[{"kind": "relay", "value": "https://friends.example.workers.dev"}])
    # 12-28 根因（PR 161 CI 30 秒超时；本地和 test_refresh_music 同场跑稳定复现）：「官方中转上线了，要改回官方吗」只在设置读到之后的
    # 第一次状态轮询里问一次（flowset.js offLivePrompt）。页面刚开、这一次还没处理就点了「加入」，它随后看到「用的是自己的中转」，
    # 就把「已加入」顶掉了。真实用户不会在开窗 250ms 内点加入；测试要等这一问过去再开始：
    # 设置读到后，等两次 state 回包——轮询串行，第二次请求在第一次回包处理完（offLivePrompt 跑过）之后才发。
    P.p.wait_for_function("() => typeof SET !== 'undefined' && !!SET", timeout=10000)
    for _ in range(2):
        with P.p.expect_response(lambda r: "/api/state" in r.url, timeout=10000):
            pass
    P.js("() => FLOW.clipPeek()")
    P.p.wait_for_selector("#toast .toast-act")
    assert "加入" in P.js("() => document.querySelector('#toast').innerText")
    P.p.click("#toast .toast-act")
    P.p.wait_for_function("() => document.querySelector('#toast').innerText.includes('已加入')")
    assert wait_patch(P, "general.relay_mode", "custom")
    paths = {a["path"]: a["value"] for a in calls(P, "settings_patch")}
    assert paths["general.party_relay"] == "https://friends.example.workers.dev" and paths["general.relay_mode"] == "custom"
    P.close()


# ---------------- 首次向导最后一页 ----------------
WIZ = """() => { if (!document.querySelector('#wizard')) document.body.insertAdjacentHTML('beforeend',
  '<div class="modal wz" id="wizard"><div class="box"><div class="bd" id="wzbody"></div><div class="ft" id="wzft"></div></div></div>');
  openWizard(); wzStep = 2; renderWizard(); }"""


def test_wizard_ends_with_friends_page_that_can_be_skipped(env):
    P = F.page(env)
    P.js(WIZ)
    P.p.click("#wzft .btn.fill")                         # 第 3 步"下一步"
    P.p.wait_for_selector("#wizard .wzx")
    assert P.js("() => document.querySelector('#wzbody .step').textContent") == "第 4 / 4 步"
    assert "和朋友一起玩？" in P.js("() => document.querySelector('#wzbody').innerText")
    P.p.click("#wzft .btn.fill")                         # 完成
    P.p.wait_for_function("() => !document.querySelector('#wizard .wzx')")
    last = calls(P, "settings_save")[-1]["general"]
    assert last["player_confirmed"] is True and last["party_sync"] is True
    P.close()


RULE_KEYS = ("min_play_seconds", "event_max_delay", "phase_cut_max_wait", "beat_sync")


def test_wizard_four_pages_keep_defaults_and_save_only_what_it_asks(env):
    """2.2.x 向导 4 页：场景开关页、切歌规则页去掉了。一路走完，设置和以前一路点"下一步"一样：
    场景不写、切歌规则不写，只写语言 / 播放器 / 确认过播放器 / 组排同步。"""
    P = F.page(env)
    P.S["general"].update({"language": "", "player_confirmed": False, "min_play_seconds": 20, "event_max_delay": 3,
                           "phase_cut_max_wait": 4, "beat_sync": True})
    before = {"general": dict(P.S["general"])}
    P.js("""() => { SET = JSON.parse(JSON.stringify(SET)); SET.general.language = ''; SET.general.player_confirmed = false;
      if (!document.querySelector('#wizard')) document.body.insertAdjacentHTML('beforeend',
      '<div class="modal wz" id="wizard"><div class="box"><div class="bd" id="wzbody"></div><div class="ft" id="wzft"></div></div></div>');
      openWizard(); }""")
    steps = []
    for i in range(4):
        steps.append(P.js("() => document.querySelector('#wzbody .step').textContent"))
        P.p.click("#wzft .btn.fill")
        if i < 3:
            P.p.wait_for_function("s => (document.querySelector('#wzbody .step') || {}).textContent !== s", arg=steps[-1])
    assert steps == ["Step 1 of 4", "Step 2 of 4", "Step 3 of 4", "Step 4 of 4"]      # 没选过语言：向导默认英语
    P.p.wait_for_function("() => !document.querySelector('#wizard .wzx') && !document.querySelector('#wzbody .step')")
    saves = calls(P, "settings_save")
    assert saves and all("moments" not in a for a in saves)
    written = {k for a in saves for k in (a.get("general") or {})}
    assert written == {"language", "player", "player_confirmed", "party_sync", "onboard_v"}
    assert saves[-1]["general"]["onboard_v"] >= 1                     # 走完 = 教程完成（名人堂「新锐」按它发）
    assert not written & set(RULE_KEYS)
    assert {k: P.S["general"][k] for k in RULE_KEYS} == {k: before["general"][k] for k in RULE_KEYS}
    # 第 3 页三件事，每件三行（干什么 / 怎么改 / 改了会），图是自绘 SVG
    P.js("() => { wzStep = 2; renderWizard(); }")
    assert P.js("() => document.querySelectorAll('#wzbody .wz-keys li').length") == 3
    assert P.js("() => [...document.querySelectorAll('#wzbody .wz-keys .wz-trio')].map(d => d.querySelectorAll('dd').length)") == [3, 3, 3]
    assert P.js("() => document.querySelectorAll('#wzbody .wz-keys svg.wz-ic').length") == 3
    P.close()


def test_wizard_only_for_new_users(env):
    """老用户（选过语言、确认过播放器）升级后不重新弹向导；缺任一样才弹。"""
    P = F.page(env)
    assert P.js("() => wizardNeeded({general: {language: 'zh', player_confirmed: true}})") is False
    assert P.js("() => wizardNeeded({general: {language: '', player_confirmed: true}})") is True
    assert P.js("() => wizardNeeded({general: {language: 'zh', player_confirmed: false}})") is True
    assert P.js("() => wizardNeeded({general: {language: 'zh'}})") is True
    assert P.js("() => wizardNeeded(null)") is False
    src = open(os.path.join(F.E.UI, "index.html"), encoding="utf-8").read()
    assert "if (wizardNeeded(SET)) setTimeout(openWizard" in src
    P.close()


WZ_SHELL = """() => { SET = JSON.parse(JSON.stringify(SET)); SET.general.language = ''; SET.general.player_confirmed = false;
  if (!document.querySelector('#wizard')) document.body.insertAdjacentHTML('beforeend',
  '<div class="modal wz" id="wizard"><div class="box" style="width:min(720px,92vw)"><div class="bd" id="wzbody"></div><div class="ft" id="wzft"></div></div></div>'); }"""


@pytest.mark.parametrize("how", ["button", "esc"])
@pytest.mark.parametrize("step", [0, 1, 2, 3])
def test_wizard_every_page_can_be_skipped(env, step, how):
    """George 2026-12-18："确保用户一定有跳过的权利"。每一页（含语言、播放器）左下角都有「跳过引导」，
    键盘能 Tab 到；点它或按 Esc 都直接关掉向导，记为看过（下次不再弹），语言 / 播放器保持当前默认，不写别的设置。"""
    P = F.page(env, w=960, h=640, lang="es")
    P.js(WZ_SHELL)
    P.js(f"() => {{ openWizard(); wzStep = {step}; renderWizard(); }}")
    sk = P.js("""() => { const b = document.querySelector('#wzft .wz-skip'); if (!b) return null; const r = b.getBoundingClientRect();
        const ft = document.querySelector('#wzft').getBoundingClientRect();
        return {first: b === document.querySelector('#wzft').firstElementChild, tab: b.tabIndex, dis: b.disabled, w: r.width, h: r.height,
                inside: r.left >= ft.left && r.right <= ft.right, oneRow: [...document.querySelectorAll('#wzft .btn')].every(x => Math.abs(x.getBoundingClientRect().top - r.top) < 2)}; }""")
    assert sk and sk["first"] and sk["tab"] >= 0 and not sk["dis"] and sk["w"] > 0 and sk["h"] > 0 and sk["inside"] and sk["oneRow"], sk
    n0 = len(calls(P, "settings_save"))
    if how == "button":
        P.p.focus("#wzft .wz-skip"); P.p.keyboard.press("Enter")
    else:
        P.p.keyboard.press("Escape")
    P.p.wait_for_function("() => !document.querySelector('#wizard').classList.contains('on')")
    # skipWizard 先收起向导，再 await settings_save、用回包更新 SET；原来固定等 50ms 再查，CI runner 慢时回包还没回来（12-28）。
    # 等到 SET 真的更新（跳过 = 看过，下次启动不再弹）；产品不更新就超时红
    P.p.wait_for_function("() => wizardNeeded(SET) === false", timeout=5000)
    saves = calls(P, "settings_save")[n0:]
    assert saves and saves[-1]["general"]["player_confirmed"] is True
    assert set(saves[-1]["general"]) == {"player_confirmed", "language"}   # 跳过不写 onboard_v：跳过不算完成
    P.close()


def test_wizard_can_be_replayed_from_settings(env):
    """跳过以后能在 设置 › 通用 里「再看一遍」，从第 1 页（语言）开始。"""
    P = F.page(env)
    P.js("""() => { if (!document.querySelector('#wizard')) document.body.insertAdjacentHTML('beforeend',
      '<div class="modal wz" id="wizard"><div class="box"><div class="bd" id="wzbody"></div><div class="ft" id="wzft"></div></div></div>'); }""")
    P.js("() => openSettings('general')")
    P.p.wait_for_selector("#settings.on")
    btn = P.p.locator("#setbody button", has_text=P.js("() => t('wz_replay_go')"))
    assert btn.count() == 1
    btn.click()
    P.p.wait_for_selector("#wizard.on")
    assert P.js("() => wzStep") == 0
    assert not P.js("() => document.querySelector('#settings').classList.contains('on')")
    P.close()


@pytest.mark.parametrize("lang", ["zh", "en", "es", "ja", "ko"])
def test_wizard_pages_fit_smallest_window_without_scrolling(env, lang):
    """PM 条件：960×640 下每一页都不滚动、不出窗口，框体顶边每页都在同一位置。"""
    P = F.page(env, w=960, h=640, lang=lang)
    P.js("""() => { if (!document.querySelector('#wizard')) document.body.insertAdjacentHTML('beforeend',
      '<div class="modal wz on" id="wizard"><div class="box" style="width:min(720px,92vw)"><div class="bd" id="wzbody"></div><div class="ft" id="wzft"></div></div></div>');
      SET.players = [{id: 'netease', name: '网易云音乐'}, {id: 'qqmusic', name: 'QQ音乐'}, {id: 'spotify', name: 'Spotify'},
                     {id: 'applemusic', name: 'Apple Music'}, {id: 'kugou', name: '酷狗音乐'}]; }""")
    tops = set()
    for st in range(5):
        # 框体有进场动画 rise（translateY 12px → 0）。量的是落定后的位置：先把进场动画走完。原来在动画第 0 帧量，平时 5 页都落在同一帧所以相等，
        # 机器忙时几次取值之间动画走了几帧，顶边量成 52 / 51.5 / 50.6，测试就红了（12-28 查明，产品没问题）
        r = P.js(f"""() => {{ openWizard(); wzStep = {st}; renderWizard(); const bx = document.querySelector('#wizard .box');
            bx.getAnimations().forEach(a => a.finish()); const b = bx.getBoundingClientRect();
            const bd = document.querySelector('#wzbody');
            return {{top: b.top, bottom: b.bottom, scroll: bd.scrollHeight - bd.clientHeight, x: document.documentElement.scrollWidth - innerWidth}}; }}""")
        assert r["top"] >= 0 and r["bottom"] <= 640 and r["scroll"] <= 0 and r["x"] <= 0, (st, r)
        tops.add(round(r["top"]))
    assert len(tops) == 1, tops                     # 各页高矮不一，框体顶边不动：翻页时不上下跳
    P.close()


# ---------------- 歌单托盘 ----------------
def test_basket_add_from_library_and_search_then_save_and_use(env):
    # 2.2 UI 刷新后：＋ 在选歌面板（picker.js）的每首歌行尾，托盘宿主是面板底部的 #plb-slot
    P = F.page(env)
    P.js("() => sessionStorage.clear()")
    P.js("() => openDrawer('dragon')")
    P.p.wait_for_selector("#drawer.open")
    assert P.js("() => document.querySelector('#plb-slot').dataset.state") == "hidden"
    assert P.js("() => document.querySelectorAll('.plb-host').length") == 1           # 只有一个托盘宿主
    P.js("() => PICK.showView('lib')")
    P.p.wait_for_selector("#pk-lib .pk-row[data-sid=s1]")
    P.js("() => document.querySelector('#pk-lib .pk-row[data-sid=s1] .pk-plb-add').click()")
    P.js("() => document.querySelector('#pk-lib .pk-row[data-sid=s2] .pk-plb-add').click()")
    P.p.wait_for_function("() => PLBasket.count() === 2")
    assert P.js("() => document.querySelector('#plb-slot').dataset.state") == "peek"
    assert P.js("() => PLBasket._state.items[0]") == {"id": "s1", "name": "Legends Never Die", "artist": "Against The Current", "dur": 234}
    assert calls(P, "scene_set") == []                    # 点 ＋ 不会把这首设成场景
    P.js("() => PICK.showView('main')")
    P.p.fill("#q", "Awaken")
    P.p.wait_for_selector("#pk-main .pk-row[data-kind=ne-song] .pk-plb-add", state="attached")
    P.js("() => document.querySelector('#pk-main .pk-row[data-kind=ne-song] .pk-plb-add').click()")
    P.p.wait_for_function("() => PLBasket.count() === 3")
    assert P.js("() => PLBasket._state.items[2]") == {"id": "n1", "name": "Awaken", "artist": "League of Legends", "dur": 201}
    assert "小龙歌单" == P.js("() => document.querySelector('#plb-slot .plb-nm input').value")   # pl_suggest_name
    assert P.js("() => document.querySelector('#plb-slot .plb-go').textContent") == "保存并用于「小龙」"
    P.p.click("#plb-slot .plb-go")
    P.p.wait_for_function("() => document.querySelector('#plb-slot').dataset.state === 'hidden'")
    assert calls(P, "pl_create")[-1] == {"name": "小龙歌单", "songs": ["s1", "s2", "n1"], "scene": "dragon"}
    assert P.js("() => PLBasket.count()") == 0
    P.p.wait_for_function("() => document.querySelector('#toast').innerText.includes('小龙歌单')")
    assert not P.errs
    P.close()


def test_empty_basket_go_buttons_drive_the_picker(env):
    P = F.page(env)
    P.js("() => sessionStorage.clear()")
    P.js("() => openDrawer('dragon')")
    P.p.wait_for_selector("#drawer.open")
    P.js("() => PLBasket.open()")
    assert P.js("() => document.querySelector('#plb-slot').dataset.state") == "open"
    assert P.js("() => document.querySelector('#plb-slot .plb-go').disabled")
    P.p.click("#plb-slot .plb-ea .btn")                   # 去歌曲库：托盘收成一条，面板进"全部歌曲"
    assert P.js("() => document.querySelector('#plb-slot').dataset.state") == "peek"
    assert P.js("() => document.querySelector('#pk-lib').classList.contains('on')")
    P.p.click("#plb-slot .plb-head")
    P.p.click("#plb-slot .plb-ea .btn.ghost")             # 去搜索：回主视图，光标在搜索框
    assert P.js("() => document.activeElement && document.activeElement.id") == "q"
    assert P.js("() => window.PLB === window.PLBasket")
    P.close()


def test_basket_module_api_and_clear_undo(env):
    P = F.page(env)
    P.js("() => sessionStorage.clear()")
    P.js("() => openDrawer('dragon')")
    r = P.js("""() => { const B = PLBasket; B.clear(true); B.add({id: 'a', name: 'A', artist: '', dur: 60}); B.add({id: 'a', name: 'A'});
        B.add({id: 'b', name: 'B', dur: 30}); const c = B.count(); B.remove('a'); return [c, B.count(), B.has('b'), B.has('a')]; }""")
    assert r == [2, 1, True, False]
    P.p.click("#plb-slot .plb-head")
    P.p.click("#plb-slot .plb-ft .btn")                   # 清空 → 布片带"撤销"
    P.p.wait_for_selector("#toast .toast-act")
    P.p.click("#toast .toast-act")
    assert P.js("() => PLBasket.count()") == 1
    P.close()


# ---------------- 集成：官方机器人的语音提示、"发一条试试"的中转、导入链接 ----------------
def test_official_panel_says_voice_needs_own_bot_and_tests_on_official_relay(env):
    vs = {"on": True, "ready": False, "missing": ["token"], "deps": {}, "voices": [], "voice": None, "lang": "zh",
          "invite_perms": 3197952, "last": {}, "running": False, "official_no_voice": True}
    P = F.page(env, general={"discord_mode": "official", "discord_link_key": "ab" * 16, "discord_official_guild_name": "Friday Squad",
                             "discord_official_channel_id": "c1", "discord_official_channel_name": "post-game", "voice_enabled": True,
                             "relay_mode": "custom", "party_relay": "https://mine.example.workers.dev"},
               voice_status={"ok": True, "data": vs})
    TS.open_sec(P, "report")
    P.p.wait_for_selector("#setbody .fx-offbox .fx-vnote .fx-st[data-k=warn]")
    vn = P.js("() => document.querySelector('#setbody .fx-vnote').innerText")
    assert "桌面软件的语音播报要用自己的机器人" in vn and "/绑定" in vn       # 2026-12-19：本机语音 vs 云端官方机器人
    assert calls(P, "voice_status")[-1]["general"]["discord_mode"] == "official"
    P.p.click("#setbody .fx-offbox .fx-test .btn")
    P.p.wait_for_function("() => document.querySelector('#setbody .fx-test .fx-msg').textContent")
    sent = calls(P, "discord_bot_test")[-1]
    # 组排用自己的中转，官方机器人仍走官方中转
    assert sent["discord_mode"] == "official" and sent["discord_link_key"] == "ab" * 16 and sent["relay"] == F.OFFICIAL
    assert sent["discord_official_channel_id"] == "c1" and "discord_channel_id" not in sent
    P.close()


def test_import_link_routes_playlists_to_sync_and_songs_to_add_link(env):
    song = {"id": "186016", "name": "晴天", "artist": "周杰伦", "dur": 269}
    P = F.page(env, pl_sync={"ok": True, "data": {"seq": 7}},
               add_link={"ok": True, "data": {"type": "song", "item": song}})
    P.js("() => { SET.general.player = 'netease'; }")
    r = P.js("() => importLink('分享歌单 https://music.163.com/#/playlist?id=24381616&userid=1 来听', 'dragon')")
    assert r == {"type": "playlist", "seq": 7}
    assert calls(P, "pl_sync") == [{"url": "分享歌单 https://music.163.com/#/playlist?id=24381616&userid=1 来听", "scene": "dragon"}]
    assert P.js("() => document.querySelector('#syncbar').classList.contains('on')")       # 沿用进度条
    P.js("() => { SYNC = null; }")
    r = P.js("() => importLink('https://music.163.com/song?id=186016', 'baron')")
    assert r["type"] == "song" and r["item"]["id"] == "186016" and r["scene"] == "baron"
    assert calls(P, "add_link")[-1] == {"url": "https://music.163.com/song?id=186016", "scene": "baron"}
    assert calls(P, "scene_set")[-1] == {"scene": "baron", "type": "song", "ref": "186016"}
    # 失败：reject 一个带人话 message 和短码 code 的 Error
    err = "e => ({code: e.code, msg: e.message})"
    bad = P.js(f"() => importLink('hello', 'baron').catch({err})")
    assert bad["code"] == "bad_link" and "网易云和 Spotify" in bad["msg"]
    sp = P.js(f"() => importLink('https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M', 'baron').catch({err})")
    assert sp["code"] == "wrong_player" and "Spotify" in sp["msg"] and "播放器" in sp["msg"]
    assert P.js(f"() => importLink('', 'baron').catch({err})")["code"] == "empty"
    assert P.js(f"() => importLink('https://music.163.com/album?id=1', '').catch({err})")["code"] == "album"
    assert len(calls(P, "pl_sync")) == 1 and len(calls(P, "add_link")) == 1                # 本地就拦下了，没打后端
    P.close()


def test_import_link_backend_errors_become_plain_words(env):
    P = F.page(env, add_link={"ok": False, "error": "bad_link"}, pl_sync={"ok": False, "error": "sync_busy"})
    P.js("() => { SET.general.player = 'netease'; SYNC = null; }")
    err = "e => ({code: e.code, msg: e.message})"
    a = P.js(f"() => importLink('https://music.163.com/song?id=1', 'baron').catch({err})")
    assert a["code"] == "bad_link" and "认不出" in a["msg"]
    b = P.js(f"() => importLink('https://music.163.com/playlist?id=2', 'baron').catch({err})")
    assert b["code"] == "sync_busy" and "正在同步" in b["msg"]
    assert P.js("() => typeof PLBasket.importLink === 'function' && PLBasket.importLink === importLink")
    P.close()


def test_official_voice_channel_option_and_fallback(env):
    """George 2026-12-19：下拉多一项「我所在的语音频道」；选了 → 存 discord_official_voice_first，下面多一行"不在语音里时发到"
    （还是 discord_official_channel_id）；再选回普通频道 → 关掉、那一行消失。"""
    P = F.page(env)
    TS.open_sec(P, "report")
    P.p.click("#setbody .fx-opt[data-m=official]")
    P.p.click("#setbody .fx-offbox .btn.fill")
    P.p.wait_for_selector("#setbody .fx-offbox select", timeout=8000)
    sel = "#setbody .fx-offbox .fx-ch > .inl select"
    opts = P.js(f"() => [...document.querySelectorAll('{sel} option')].map(o => o.value)")
    assert opts[1] == "__voice__"                                                    # 紧跟在占位项后面
    assert P.js("() => document.querySelector('#setbody .fx-offbox .fx-ch-fb')") is None
    P.p.select_option(sel, "__voice__")
    assert wait_patch(P, "general.discord_official_voice_first", True)
    P.p.wait_for_selector("#setbody .fx-offbox .fx-ch-fb select")
    assert P.js(f"() => document.querySelector('{sel}').value") == "__voice__"
    fb = P.js("() => [...document.querySelectorAll('#setbody .fx-offbox .fx-ch-fb select option')].map(o => o.value)")
    assert "__voice__" not in fb and "c1" in fb
    assert P.js("() => document.querySelector('#setbody .fx-offbox .fx-ch-fb select').value") == "c2"   # 之前自动选的频道当退路
    P.p.select_option("#setbody .fx-offbox .fx-ch-fb select", "c1")
    assert wait_patch(P, "general.discord_official_channel_id", "c1")
    assert "不在语音里时发到" in P.js("() => document.querySelector('#setbody .fx-offbox .fx-ch').innerText")
    P.p.select_option(sel, "c2")
    assert wait_patch(P, "general.discord_official_voice_first", False)
    P.p.wait_for_function("() => !document.querySelector('#setbody .fx-offbox .fx-ch-fb')")
    assert not P.dialogs and not P.errs
    P.close()
