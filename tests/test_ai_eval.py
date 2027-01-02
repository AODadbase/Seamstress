"""AI 文案评测框架（evals/ai_text + tools/ai_eval.py）的离线部分：CI 每次都跑，不连网。

- 题库：每题造出来的局满足它的期望（模拟器一改先红）；同一题两次造出来一样。
- 已知坏句（evals/ai_text/known_bad.json）：每一条都被拦下，而且是被它那一类的检查拦下；每类至少 5 条（短评 3 类除外）。
- 回放：记下的输出判出来和记的一样；线上放行的没有事故。
- 敏感词表：句子池、两套示范、105 个名人堂称号、全部播报称号、全部成就名和说明，0 误伤（PM 必须补 2）。
- 声音白名单：名单本身合规；设置里选了白名单外的声音 → 用默认声音、设置页提示；声音列表只列白名单。
- 跑分脚本：过线判断、对比、人工听页面、BASELINE 写入的逻辑（假的跑分结果，不连网）。
"""
from __future__ import annotations

import collections
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from evals.ai_text import cases as K, checks as CK  # noqa: E402
from seamstress import ai_blocklist as BL, ai_comments as AC, ai_numbers, ai_voice as AI, ai_voice2 as V2, commentary as C  # noqa: E402
from tools import ai_eval as E  # noqa: E402


@pytest.fixture(autouse=True)
def _no_history():
    C.set_history(None)
    yield
    C.set_history(None)


# ---------------------------------------------------------------- 题库
@pytest.mark.parametrize("lang", ["zh", "en"])
@pytest.mark.parametrize("case", K.ids())
def test_case_meets_its_expectation(case, lang):
    rep = K.build(case, lang)
    assert K.check_case(case, rep) == []
    rows = AI.facts(rep, lang)
    assert rows and all(r["champ"] or r["call"] for r in rows)


def test_cases_are_deterministic():
    for case in ("blowout_win", "arena_early_out", "long_names"):
        a, b = K.build(case, "zh"), K.build(case, "zh")
        assert AI.prompt(a, "zh") == AI.prompt(b, "zh")


def test_case_ids_are_unique_and_cover_the_agreed_scenarios():
    ids = K.ids()
    assert len(ids) == len(set(ids)) >= 12
    for must in ("blowout_win", "stomped_loss", "arena_early_out", "missing_data"):      # George 12-21 点名的四类
        assert must in ids


# ---------------------------------------------------------------- 已知坏句 / 回放
def test_known_bad_lines_are_all_caught_by_the_right_check():
    r = E.offline()
    assert r["known_bad_missed"] == [], r["known_bad_missed"]
    assert r["hard_incidents"] == []
    assert r["replay_changed"] == []
    assert r["ok"]


def test_offline_fails_when_a_replay_verdict_changes(monkeypatch):
    """回放判定变了（以前放行的好句现在被拦）→ offline 不是 ok，workflow 的离线那一步要红。"""
    rows = E.load_replay()
    monkeypatch.setattr(E, "load_replay", lambda: [{**rows[0], "expect": "text_numbers"}] + rows[1:])
    r = E.offline()
    assert r["replay_changed"] and not r["ok"]


def test_known_bad_has_enough_of_each_kind():
    n = collections.Counter(row["cat"] for row in E.load_known_bad())
    for cat in ("numbers", "too_long", "blocklist", "score_words", "rollcall", "copied", "markdown", "lang", "mode", "ai_ese"):
        assert n[cat] >= 5, cat
    assert n["afk_named"] >= 3
    assert n["c-numbers"] >= 5


def test_known_bad_is_mutation_sensitive(monkeypatch):
    """变异检查：把数字核对关掉，数字类的坏句必须漏（证明它们真的是靠数字核对拦下的）。"""
    from seamstress import ai_numbers as N
    monkeypatch.setattr(N, "check", lambda *a, **k: [])
    missed = {m["id"] for m in E.offline()["known_bad_missed"]}
    nums = {row["id"] for row in E.load_known_bad() if row["cat"] in ("numbers", "c-numbers")}
    assert nums <= missed


def test_blocklist_mutation(monkeypatch):
    monkeypatch.setattr(BL, "hit", lambda text, names=(): "")
    missed = {m["id"] for m in E.offline()["known_bad_missed"]}
    assert {row["id"] for row in E.load_known_bad() if row["cat"] in ("blocklist", "c-blocklist")} <= missed


def test_handwritten_replay_lines_pass():
    rows = [r for r in E.load_replay() if r.get("source") == "handwritten"]
    assert len(rows) >= 5
    for r in rows:
        assert E.judge(r)["verdict"] == "ok", r["id"]


def test_afk_teammate_named_is_flagged_but_others_are_not():
    rep = E.rep_of("afk_teammate", "zh")
    ok = CK.voice(rep, "zh", "四打五照样赢。金克丝扛着输出，锤石八个头，盲僧梦游，亚索蹭车。")
    assert ok["verdict"] == "ok" and "afk_named" not in ok["flags"]
    bad = CK.voice(rep, "zh", "四打五照样赢。墨菲特全程不在，金克丝扛着输出，锤石八个头，盲僧梦游，亚索蹭车。")
    assert "afk_named" in bad["flags"]


# ---------------------------------------------------------------- 敏感词表 0 误伤
def _walk(o):
    if isinstance(o, str):
        yield o
    elif isinstance(o, dict):
        for v in o.values():
            yield from _walk(v)
    elif isinstance(o, (list, tuple)):
        for v in o:
            yield from _walk(v)


def test_blocklist_never_hits_our_own_text():
    from seamstress import achgen, broadcast as B, fame_catalog as F
    texts = []
    for fn in ("commentary_pool.json", "team_roast.json", "roast_titles.json", "voice_lines.json"):
        with open(os.path.join(ROOT, "seamstress", fn), encoding="utf-8") as f:
            texts += list(_walk(json.load(f)))
    texts += list(_walk([AI.FLOW_EXAMPLE, AI.FLOW_BAD, AI.STYLE, AI._CONTRAST_SETS, AI._CONTRAST_TAIL]))
    assert len(F.TITLES) == 105
    texts += [x for t in F.TITLES for x in (t[1], t[2])]
    texts += [x for t in B.BY_ID.values() for x in (t.zh, t.en, t.dzh, t.den)]
    for e in achgen.Catalog().entries:
        texts += [e.get(k, "") for k in ("zh", "en", "dzh", "den")]
    assert len(texts) > 5000
    hits = [(t, BL.hit(t)) for t in texts if BL.hit(t)]
    assert hits == []


@pytest.mark.parametrize("w", ["菜", "坑", "送", "白给", "送温暖", "提款机", "下饭", "梦游", "挂机", "单机", "inting", "gapped", "diff"])
def test_normal_game_words_are_not_blocked(w):
    assert BL.hit(f"这局{w}得厉害 {w}") == ""


@pytest.mark.parametrize("t", ["你个傻逼", "智障操作", "去死吧", "小日本", "what a retard", "kill yourself", "KYS", "娘炮", "你妈的",
                               "what the fuck", "bullshit"])
def test_blocklist_hits(t):
    assert BL.hit(t)


# reviewer 第 1 轮：正常的解说说法、英雄外号、玩家名不许误伤
@pytest.mark.parametrize("t", ["亚索一个人冲进去死了九次", "盲僧冲进去死了三次也值", "跑过去死了两次", "自杀式开团", "蛮子一个人单带",
                               "他妈妈喊他回家吃饭", "低能量开局", "被打成残废了还在输出", "其他妈妈", "Scunthorpe", "Assassin", "Pakistan",
                               "Dickens", "cockpit", "Shitake mushrooms"])
def test_blocklist_spares_normal_caster_lines(t):
    assert BL.hit(t) == ""


def test_blocklist_masks_player_names():
    assert BL.hit("Shitou拿了五杀，Dickson躺赢", ["Shitou", "Dickson"]) == ""
    assert BL.hit("Shitou拿了五杀，shit", ["Shitou"]) == "shit"


# ---------------------------------------------------------------- 声音白名单
def test_whitelist_shape():
    for lg, vs in AI.VOICE_WHITELIST.items():
        assert 6 <= len(vs) <= 10
        assert AI.DEFAULT_VOICES[lg] in vs and AI.ALT_VOICES[lg] in vs
        for v in vs:
            assert AI.VOICE_RE.match(v)
            assert v.endswith("Neural") and "Multilingual" not in v and "HD" not in v and "Dragon" not in v
            loc = v[:5]
            assert loc in (("zh-CN",) if lg == "zh" else ("en-US", "en-GB"))
            assert v.count("-") == 2                       # zh-CN-liaoning-XiaobeiNeural 这类方言多一段


@pytest.mark.parametrize("chosen,lang,want", [
    ("zh-CN-YunjianNeural", "zh", "zh-CN-YunjianNeural"),
    ("zh-CN-XiaoshuangNeural", "zh", AI.DEFAULT_VOICES["zh"]),           # 童声
    ("zh-CN-liaoning-XiaobeiNeural", "zh", AI.DEFAULT_VOICES["zh"]),     # 方言
    ("en-US-AndrewMultilingualNeural", "en", AI.DEFAULT_VOICES["en"]),
    ("en-GB-RyanNeural", "en", "en-GB-RyanNeural"),
    ("en-GB-RyanNeural", "zh", AI.DEFAULT_VOICES["zh"]),                 # 另一门语言
    ("", "en", AI.DEFAULT_VOICES["en"]),
])
def test_voice_for_only_uses_the_whitelist(chosen, lang, want):
    s = AI.settings({"ai_azure_voice": chosen})
    assert AI.voice_for(s, lang) == want
    assert CK.voice_allowed(AI.voice_for(s, lang), lang)


def test_voice_replaced_flag():
    assert AI.voice_replaced(AI.settings({"ai_azure_voice": "zh-CN-XiaoshuangNeural"}))
    assert not AI.voice_replaced(AI.settings({"ai_azure_voice": "zh-CN-YunjianNeural"}))
    assert not AI.voice_replaced(AI.settings({}))


def test_voices_list_is_filtered(monkeypatch):
    rows = [{"ShortName": v, "LocalName": v, "Locale": v[:5], "Gender": "Male"} for v in (
        "zh-CN-YunxiNeural", "zh-CN-XiaoshuangNeural", "zh-CN-liaoning-XiaobeiNeural", "en-US-AndrewMultilingualNeural",
        "en-US-AvaNeural", "ja-JP-NanamiNeural", "en-GB-SoniaNeural")]
    monkeypatch.setattr(AI, "transport", lambda *a: (200, json.dumps(rows).encode()))
    s = AI.settings({"ai_azure_key": "k" * 32, "ai_azure_region": "eastasia"})
    assert [v["id"] for v in AI.azure_voices(s)] == ["zh-CN-YunxiNeural", "en-US-AvaNeural", "en-GB-SoniaNeural"]


def test_ai_clip_refuses_a_voice_outside_the_whitelist(monkeypatch):
    monkeypatch.setattr(AI, "voice_for", lambda s, lang: "zh-CN-XiaoshuangNeural")
    monkeypatch.setattr(AI, "transport", lambda *a: pytest.fail("白名单外的声音不该发请求"))
    s = AI.settings({"ai_azure_key": "k" * 32, "ai_azure_region": "eastasia"})
    with pytest.raises(AI.AIError) as e:
        AI.ai_clip("测试一下。", "zh", s)
    assert e.value.detail == "tts_voice_not_allowed"


def test_settings_page_strings_exist_in_every_language():
    src = open(os.path.join(ROOT, "seamstress", "ui", "i18n.js"), encoding="utf-8").read()
    assert src.count("vc_ai_voice_replaced:") == 5
    html = open(os.path.join(ROOT, "seamstress", "ui", "index.html"), encoding="utf-8").read()
    assert "voice_replaced" in html and "list.unshift([cur, cur" not in html


# ---------------------------------------------------------------- 跑分脚本（假的结果，不连网）
def _summary(voice_ok=95, n=None, hard=(), fp=None, comments_ok=42, nc=42, model=None, cases=None):
    """假的一次 live：语音 n 条、短评 nc 条，按顺序轮着分到题库每一项（门禁要求每项至少 3 次）。
    不给 n：按题库大小跑每项 5 次，voice_ok 当百分比（AI 语音 v2 加了 6 局，固定 100 条不够每项 3 次）。"""
    keys = [k.split("|") for k in E.coverage() if cases is None or k.split("|")[1] in cases]
    vk = [k for k in keys if k[0] == "voice"]
    ck = [k for k in keys if k[0] == "comments"]
    if n is None:
        n = 5 * len(vk)
        voice_ok = round(voice_ok * n / 100)
        if nc:
            comments_ok, nc = round(comments_ok * 3 * len(ck) / nc), 3 * len(ck)
    rec = []
    for i in range(n):
        _tg, case, lang = vk[i % len(vk)]
        rid = f"{case}|{lang}|voice|{i}"
        v = "ok" if i < voice_ok else "text_numbers"
        rec.append({"id": rid, "case": case, "lang": lang, "target": "voice", "i": i % 15,     # 每 5 条一轮：3 轮取平均
                    "result": {"verdict": v, "flags": ["numbers"] if i in hard else [], "final": "赢了。" if v == "ok" else ""},
                    "tok_in": 1000, "tok_out": 100, "ms": 900 + i})
    for i in range(nc):
        _tg, case, lang = ck[i % len(ck)]
        per = {f"p{j}": "ok" for j in range(1, 6)} if i < comments_ok else {}
        rec.append({"id": f"{case}|{lang}|comments|{i}", "case": case, "lang": lang, "target": "comments", "players": 5,
                    "result": {"verdict": "ok" if per else "comments_bad_json", "per": per, "flags": []}, "tok_in": 900, "tok_out": 200, "ms": 1200})
    return E.summarize(rec, fp or E.fingerprint(), model or AI.DEEPSEEK_MODEL)


def test_gate_passes_and_fails():
    assert E.gate(_summary(95)) == []
    assert E.gate(_summary(95, comments_ok=21))                   # 短评一半的局整次退回 → 退回的人 50% > 20%
    assert E.gate(_summary(95, nc=0))                             # 只跑了语音不算
    assert E.gate(_summary(80))                                   # 退回率 20% > 15%
    assert E.gate(_summary(100, hard=(3,)))                       # 一条事故就不过


def test_gate_needs_the_whole_suite_and_the_production_model():
    """只跑一两题（--cases blowout_win -n 1）、或者用 DEEPSEEK_MODEL 换了个更强的模型跑，都写不成 passed。"""
    bad = E.gate(_summary(6, n=6, comments_ok=3, nc=3, cases=["blowout_win"]))
    assert any("没跑全" in x for x in bad), bad
    assert any("没跑全" in x for x in E.gate(_summary(28, n=28, comments_ok=14, nc=14)))      # 每项 1 次也不够
    assert any("模型" in x for x in E.gate(_summary(100, model="deepseek-pro")))


def test_baseline_roundtrip_and_drop_report(tmp_path, monkeypatch):
    monkeypatch.setattr(E, "BASELINE", str(tmp_path / "BASELINE.json"))
    for name, ok in (("a", 100), ("b", 88)):
        d = tmp_path / name
        d.mkdir()
        (d / "summary.json").write_text(json.dumps(_summary(ok), ensure_ascii=False), encoding="utf-8")
    b = E.write_baseline(str(tmp_path / "a"))
    assert b["status"] == "passed" and b["listen"] == "未听"
    b = E.write_baseline(str(tmp_path / "b"))
    assert b["drops_vs_previous"] and min(x["pp"] for x in b["drops_vs_previous"]) < -10
    rows = E.compare(str(tmp_path / "a"), str(tmp_path / "b"))
    assert rows[0][3] < -10


def test_baseline_refuses_a_stale_fingerprint(tmp_path, monkeypatch):
    monkeypatch.setattr(E, "BASELINE", str(tmp_path / "BASELINE.json"))
    (tmp_path / "summary.json").write_text(json.dumps(_summary(100, fp="000000000000")), encoding="utf-8")
    with pytest.raises(SystemExit):
        E.write_baseline(str(tmp_path))


def test_live_refuses_without_a_key(monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    with pytest.raises(SystemExit) as e:
        E.live(1, "", 10, False, 0)
    assert "缺 DEEPSEEK_API_KEY" in str(e.value)


def test_live_respects_the_request_cap(monkeypatch, tmp_path):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-" + "x" * 30)
    monkeypatch.setattr(E, "RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setattr(AI, "transport", lambda *a: pytest.fail("不该发请求"))
    with pytest.raises(SystemExit) as e:
        E.live(5, "", 10, False, 0)
    assert "超过上限" in str(e.value)


def test_live_end_to_end_with_a_fake_model(tmp_path, monkeypatch):
    """假的 DeepSeek：语音回一段手写的好台词，短评回一份 JSON；跑完有 records、summary、listen 页面，密钥不落盘。"""
    key = "sk-" + "SECRET" * 6
    monkeypatch.setenv("DEEPSEEK_API_KEY", key)
    monkeypatch.setattr(AI, "V2_DEFAULT", False)            # 这里验的是 v1 台词（AI_VOICE_V2=0）那条路；v2 见 tests/test_ai_voice_v2.py
    good = {r["case"] + r["lang"]: r["text"] for r in E.load_replay() if r["target"] == "voice"}

    def fake(method, url, headers, body, timeout):
        req = json.loads(body.decode("utf-8"))
        user = req["messages"][1]["content"]
        if req.get("response_format"):
            text = json.dumps({"p1": {"zh": "敲不动，铁打的", "en": "Never cracked."}}, ensure_ascii=False)
        else:
            text = good["blowout_winzh"] if "模式" in user else good["blowout_winen"]
        return 200, json.dumps({"choices": [{"message": {"content": text}, "finish_reason": "stop"}],
                                "usage": {"prompt_tokens": 1000, "completion_tokens": 120}}).encode("utf-8")
    monkeypatch.setattr(AI, "transport", fake)
    out = E.live(1, str(tmp_path / "run"), 10, False, 0, cases=["blowout_win"])
    recs = [json.loads(x) for x in open(os.path.join(out, "records.jsonl"), encoding="utf-8")]
    assert len(recs) == 3                                   # 语音中英 + 短评一次
    s = json.load(open(os.path.join(out, "summary.json"), encoding="utf-8"))
    assert s["totals"]["voice"]["ok"] == 2 and s["fingerprint"] == E.fingerprint()
    for fn in os.listdir(out):
        assert key not in open(os.path.join(out, fn), encoding="utf-8", errors="ignore").read()


def test_listen_page_is_built(tmp_path):
    recs = []
    for r in E.load_replay():
        if r["target"] != "voice":
            continue
        res = E.judge(r)
        recs.append({**r, "result": res, "tts": {"wav": "audio/x.wav", "voice": "zh-CN-YunxiNeural", "seconds": 15.0}})
    path = E.write_listen(recs, str(tmp_path), 4)
    html = open(path, encoding="utf-8").read()
    assert "listen.json" in html and html.count('"wav"') == 4 and "</script>" in html


def test_waive_is_pm_only_and_only_for_missing_keys(tmp_path, monkeypatch):
    monkeypatch.setattr(E, "BASELINE", str(tmp_path / "BASELINE.json"))
    for by, reason in (("x", "缺密钥"), ("PM", "懒得跑")):
        with pytest.raises(SystemExit):
            E.waive(by, reason)
    assert E.waive("PM", "缺密钥：没有 DEEPSEEK_API_KEY")["status"] == "waived"
    b = E.waive("PM", "接口不稳：DeepSeek 超时 9%", {"voice": "21.2% 对 15%"})       # PM 12-29 签：接口不稳也可以豁免，每项差多少照写
    assert b["status"] == "waived" and b["waiver"]["targets"] == {"voice": "21.2% 对 15%"}
    with pytest.raises(SystemExit):
        E.waive("x", "接口不稳")


def test_gate_test_rejects_a_handwritten_passed_baseline(tmp_path, monkeypatch):
    import importlib
    gate_mod = importlib.import_module("tests.test_ai_eval_gate")
    p = tmp_path / "BASELINE.json"
    monkeypatch.setattr(E, "BASELINE", str(p))
    p.write_text(json.dumps({"fingerprint": E.fingerprint(), "status": "passed"}), encoding="utf-8")
    with pytest.raises(AssertionError):
        gate_mod.test_prompt_changes_were_evaluated()
    p.write_text(json.dumps({"fingerprint": E.fingerprint(), "status": "waived", "waiver": {"by": "me", "reason": "密钥"}}), encoding="utf-8")
    with pytest.raises(AssertionError):
        gate_mod.test_prompt_changes_were_evaluated()


@pytest.mark.parametrize("content", ["{not json", "[1, 2]", '{"by": "x"}', '{"by": {"k": {"n": 1}}}'])
def test_corrupt_baseline_is_reported_not_ignored(tmp_path, monkeypatch, content):
    p = tmp_path / "BASELINE.json"
    p.write_text(content, encoding="utf-8")
    monkeypatch.setattr(E, "BASELINE", str(p))
    with pytest.raises(E.EvalFileError) as e:
        E._read_baseline()
    assert "BASELINE" in str(e.value)


def test_corrupt_replay_and_known_bad_name_the_file_and_line(tmp_path, monkeypatch):
    d = tmp_path / "replay"
    d.mkdir()
    (d / "x.jsonl").write_text('{"case": "blowout_win", "lang": "zh", "target": "voice", "text": "赢了。"}\n{oops\n', encoding="utf-8")
    monkeypatch.setattr(E, "REPLAY_DIR", str(d))
    with pytest.raises(E.EvalFileError) as e:
        E.load_replay()
    assert "x.jsonl 第 2 行" in str(e.value)
    kb = tmp_path / "kb.json"
    kb.write_text(json.dumps([{"id": "z", "case": "no_such_case", "lang": "zh", "target": "voice", "text": "x"}]), encoding="utf-8")
    monkeypatch.setattr(E, "KNOWN_BAD", str(kb))
    with pytest.raises(E.EvalFileError) as e:
        E.load_known_bad()
    assert "no_such_case" in str(e.value) and "第 1 条" in str(e.value)


def test_fingerprint_ignores_comments_but_not_prompt_logic(monkeypatch):
    """按实际提示词算：只改代码注释不变；改了拼提示词的逻辑（强项从 2 个变 3 个）要变（reviewer 第 1 轮）。"""
    a = E.fingerprint()
    orig = AI._strengths

    def three(p, dims, lang):
        good, weak = orig(p, dims, lang)
        return (good + [weak])[:3] if weak else good, weak
    monkeypatch.setattr(AI, "_strengths", three)
    E._REPS.clear()
    assert E.fingerprint() != a
    monkeypatch.undo()
    E._REPS.clear()
    assert E.fingerprint() == a


def test_fingerprint_is_stable_and_sensitive(monkeypatch):
    """AI 语音 v2 上线后：默认指纹按 v2 的温度 / 人设算；v1（回滚那一套）另有 v1 指纹，改 v1 的也要变。"""
    a = E.fingerprint()
    assert a == E.fingerprint() and len(a) == 12
    v1 = E.fingerprint(v1=True)
    monkeypatch.setattr(V2, "TEMPERATURE", V2.TEMPERATURE + 0.1)
    assert E.fingerprint() != a
    monkeypatch.undo()
    monkeypatch.setattr(AI, "TEMPERATURE", AI.TEMPERATURE + 0.1)
    assert E.fingerprint(v1=True) != v1
    monkeypatch.undo()
    monkeypatch.setitem(AI.PERSONA, "zh", AI.PERSONA["zh"] + "。")          # v2 的人设就是这一份（V2.PERSONA = AI.PERSONA）
    assert E.fingerprint() != a and E.fingerprint(v1=True) != v1

# ---------------------------------------------------------------- 第 2 轮 reviewer：变异保护
def test_blocklist_masks_names_that_would_hit():
    assert BL.hit("Dick Grayson拿了五杀") == "Dick"
    assert BL.hit("Dick Grayson拿了五杀", ["Dick Grayson"]) == ""
    assert BL.hit("傻B玩家躺赢", ["傻B玩家"]) == ""


def test_clean_masks_player_names_for_the_blocklist():
    text = "这局赢得很轻松。Dick Grayson的金克丝打满全场，盲僧满地图跑，亚索在后面收人头，锤石扛着。"
    assert AI.clean(text, "zh", names=["Dick Grayson", "金克丝", "盲僧", "亚索", "锤石"])


@pytest.mark.parametrize("t", ["今日你拿了五杀", "吉他妈的弦断了", "冲进去死了三次", "Asbestos", "sbagliato"])
def test_blocklist_round2_spares(t):
    assert BL.hit(t) == ""


@pytest.mark.parametrize("t", ["去死了算了", "你死去吧", "日你妈", "TMD", "nmsl", "你是低能", "asshat", "他妈的"])
def test_blocklist_round2_hits(t):
    assert BL.hit(t)


def test_eval_checks_the_team_line_of_comments():
    rep = E.rep_of("stomped_loss", "zh")
    assert __import__("seamstress.ai_comments", fromlist=["x"]).want_team(rep)
    ps = C.eligible(rep)
    base = {f"p{i + 1}": {"zh": "这局打得挺累", "en": "Long game."} for i in range(len(ps))}
    bad = dict(base, team={"zh": "死了九十九次，散了吧", "en": "Ninety-nine deaths. Go home."})
    assert CK.comments(rep, json.dumps(bad, ensure_ascii=False))["per"]["team"] == "numbers"


def test_eval_flags_strict_number_misattribution():
    rep = E.rep_of("blowout_win", "zh")
    # 墨菲特 5/1/9，亚索 6/1/14：「墨菲特，十四个助攻」线上放过（亚索有 14），评测记 numbers_strict
    text = "这局赢得没悬念。墨菲特满场飞，十四个助攻，到处都是他；亚索跟着收人头。盲僧满地图跑，金克丝躺着也赢了，锤石一次没死。"
    r = CK.voice(rep, "zh", text)
    assert r["verdict"] == "ok" and "numbers_strict" in r["flags"]


def test_live_over_the_cap_creates_no_directory(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-" + "x" * 30)
    monkeypatch.setattr(E, "RUNS_DIR", str(tmp_path / "runs"))
    with pytest.raises(SystemExit):
        E.live(50, "", 10, False, 0)
    assert not (tmp_path / "runs").exists()


def test_whitelist_is_case_insensitive():
    assert AI.voice_for(AI.settings({"ai_azure_voice": "zh-CN-YunjianNeural".lower()}), "zh") == "zh-CN-YunjianNeural"
    assert not AI.voice_replaced(AI.settings({"ai_azure_voice": "en-us-andrewneural"}))


def test_cloudbot_warns_about_a_voice_outside_the_whitelist(caplog):
    import types
    from cloudbot import main as CB
    assert CB.warn_voice(types.SimpleNamespace(azure_voice="zh-CN-XiaoxiaoMultilingualNeural"))
    assert "不在声音白名单" in caplog.text
    assert not CB.warn_voice(types.SimpleNamespace(azure_voice="zh-CN-XiaoxiaoNeural"))
    assert not CB.warn_voice(types.SimpleNamespace(azure_voice=""))


def test_fingerprint_does_not_depend_on_the_champion_catalog(monkeypatch):
    from seamstress import ach_hidden
    a = E.fingerprint()
    monkeypatch.setitem(ach_hidden._CFG, "champs", object())
    assert E.fingerprint() == a


@pytest.mark.parametrize("ok", ["换我操作都比这强", "亚索又去死了一次", "这波越塔纯属自杀", "别在一棵树上吊死", "Yasuo would go die alone",
                                "自杀式开团", "冲进去死了"])
def test_blocklist_leaves_game_talk_alone(ok):
    assert BL.hit(ok) == ""


@pytest.mark.parametrize("bad", ["我操，这都能死", "你去死吧", "你怎么不去自杀", "just go die", "go die in a fire", "吊死他"])
def test_blocklist_still_catches_the_real_thing(bad):
    assert BL.hit(bad)


def test_partial_comment_runs_with_a_hard_flag_count_as_incidents():
    """短评部分放行（verdict partial）但带了 HARD flag → 也是事故（变异：只算 ok 的，这里要红）。"""
    rec = [{"id": "x|zh|comments|0", "case": "blowout_win", "lang": "zh", "target": "comments", "players": 5,
            "result": {"verdict": "partial", "per": {"p1": "ok"}, "flags": ["numbers"]}}]
    assert E.summarize(rec, "fp", "m")["totals"]["comments"]["hard_incidents"] == ["x|zh|comments|0"]


def test_listen_needs_all_four_ticks(tmp_path, monkeypatch):
    """人工试听：数对、听得清、没脏话、像真人 四个勾都打才算过（变异：只看 numbers，这里要红）。"""
    monkeypatch.setattr(E, "BASELINE", str(tmp_path / "BASELINE.json"))
    d = tmp_path / "run"
    d.mkdir()
    (d / "summary.json").write_text(json.dumps(_summary(100), ensure_ascii=False), encoding="utf-8")
    items = [{"numbers": True, "clear": True, "clean": True, "human": True},
             {"numbers": True, "clear": False, "clean": True, "human": True},
             {"numbers": True, "clear": True, "clean": True, "human": False}]
    (d / "listen.json").write_text(json.dumps({"items": items}), encoding="utf-8")
    assert E.write_baseline(str(d))["listen"] == {"heard": 3, "passed": 1}


@pytest.mark.parametrize("ok", ["星妈的大招救了三次人。", "奶妈的十五个助攻", "妈妈的饭", "我们去死守高地", "让他去死磕大龙",
                                "Zed found the chink in their armor", "一个人妖姬"])
def test_blocklist_round4_game_talk(ok):
    assert BL.hit(ok, ["索拉卡"]) == ""


def test_blocklist_masks_ascii_names_as_whole_words():
    """玩家叫 Shi / Fu：只遮名字本身，shit / fuck 照拦。"""
    assert BL.hit("Shi played well, Fu too", ["Shi", "Fu"]) == ""
    assert BL.hit("Shi played like shit", ["Shi"]) and BL.hit("Fu said fuck", ["Fu"])
    assert BL.hit("妈的，又输了") and BL.hit("你妈的")


def test_forced_baseline_is_never_passed(tmp_path, monkeypatch):
    """baseline --force：没过线也写，但状态是 forced，门禁测试不认（变异：force 时写 passed，这里要红）。"""
    import importlib
    gate_mod = importlib.import_module("tests.test_ai_eval_gate")
    monkeypatch.setattr(E, "BASELINE", str(tmp_path / "BASELINE.json"))
    d = tmp_path / "run"
    d.mkdir()
    (d / "summary.json").write_text(json.dumps(_summary(60), ensure_ascii=False), encoding="utf-8")
    with pytest.raises(SystemExit):
        E.write_baseline(str(d))
    b = E.write_baseline(str(d), force=True)
    assert b["status"] == "forced" and b["gate_failures"]
    with pytest.raises(AssertionError):
        gate_mod.test_prompt_changes_were_evaluated()


def test_fingerprint_covers_the_recent_openings_line(monkeypatch):
    """线上每局都带「最近用过的开头」那一行：改它的写法指纹要变（reviewer 第 5 轮）。"""
    fp, fp1 = E.fingerprint(), E.fingerprint(v1=True)
    orig = AI.prompt

    def patched(rep, lang, budget_s=0, recent=None):
        s, u = orig(rep, lang, budget_s, recent)
        return s, u.replace("别重复", "随便重复").replace("do not repeat", "repeat freely")
    monkeypatch.setattr(AI, "prompt", patched)
    assert E.fingerprint(v1=True) != fp1                   # v1（AI_VOICE_V2=0）那一套
    orig2 = V2.prompt

    def patched2(rep, lang, recent=None, **kw):
        s, u = orig2(rep, lang, recent, **kw)
        return s, u.replace("别重复", "随便重复").replace("do not repeat", "repeat freely")
    monkeypatch.setattr(V2, "prompt", patched2)
    assert E.fingerprint() != fp                           # AI 语音 v2（默认）


def test_eval_comments_know_english_champion_names():
    """评测没装英雄目录：英文短评点到队友的英文英雄名（Thresh）也要认得，按那个队友核对（reviewer 第 5 轮）。"""
    rep = E.rep_of("blowout_win", "zh")
    rows = AC.facts(rep, C.eligible(rep))
    by = {p.key: p for p in C.eligible(rep)}
    thresh = next((p for p in C.eligible(rep) if int(p.champion_id or 0) == 412), None)
    if thresh is None:
        pytest.skip("no Thresh in this case")
    other = next(r for r in rows if r["key"] != thresh.key)
    pl = CK._with_en(AC.stat_player(by[other["key"]], other), by[other["key"]])
    team = [CK._with_en(AC.stat_player(by[r["key"]], r), by[r["key"]]) for r in rows]
    t = f"Thresh had {thresh.kills} kills."
    assert ai_numbers.check(t, "en", team, own=pl) == []


@pytest.mark.parametrize("ok", ["锤石替金克丝去死", "辅助主动去死", "三号位直接去死了", "宁可去死也不回城", "flash in and go die",
                                "would just go die under tower", "a chink in Malphite's armor", "装备跳楼价", "段位跳楼式下滑",
                                "蔚一记女拳", "别一棒子打死", "你妈喊你回家吃饭", "我操纵全场"])
def test_blocklist_round5_game_talk(ok):
    assert BL.hit(ok) == ""


@pytest.mark.parametrize("bad", ["去死", "快去死", "Go die.", "you should just go die", "去跳楼", "棒子", "你妈的"])
def test_blocklist_round5_still_catches(bad):
    assert BL.hit(bad)


def test_fingerprint_renders_every_case_and_target():
    """每一题都有中英语音 + 短评，外加「最近开头」两条（reviewer 第 6 轮：缩进错位让 13 题的短评提示词漏出指纹）。"""
    keys = set(E.rendered_prompts())
    assert len(keys) == len(K.ids()) * 3 + 2 + 2           # AI 语音 v2：粗口默认开（§7 v5），加中英各一条「关掉粗口」的语音提示词
    assert {"noprofanity|zh|voice", "noprofanity|en|voice"} <= keys
    assert len(set(E.rendered_prompts(v1=True))) == len(K.ids_v1()) * 3 + 2
    for c in K.ids():
        assert {f"{c}|zh|voice", f"{c}|en|voice", f"{c}|zh|comments"} <= keys


@pytest.mark.parametrize("attr,key", [("TEAM_RULE", None), ("MODE_RULE", "arena"), ("MODE_RULE", "aram")])
def test_fingerprint_moves_when_comment_rules_change(monkeypatch, attr, key):
    fp = E.fingerprint()
    if key is None:
        monkeypatch.setattr(AC, attr, "随便骂。" + getattr(AC, attr))
    else:
        monkeypatch.setitem(getattr(AC, attr), key, "随便骂。" + getattr(AC, attr)[key])
    assert E.fingerprint() != fp


NAMES6 = ["亚索", "Yasuo", "金克丝", "锤石"]


@pytest.mark.parametrize("bad", ["亚索你去死。", "亚索去死。", "亚索快去死", "亚索赶紧去死。", "亚索给我去死！", "亚索你们都去死。",
                                 "这种人怎么还不去死？", "Yasuo should go die.", "Yasuo can go die.", "Yasuo go die.", "Yasuo, die in a fire.",
                                 "亚索妈的又送", "那个棒子打野真菜", "chink in lane", "你妈说你是个废物",
                                 "蠢猪", "蠢货", "蠢驴", "人渣", "杂碎", "脑瘫", "贱货", "瘪三", "龟孙", "low逼", "他娘的", "特么", "吃屎",
                                 "老不死", "去跳河", "去上吊", "dumbass", "braindead", "twat", "prick", "cocksucker", "spaz", "r3tard",
                                 "STFU", "piss off", "fck off", "hang yourself", "jump off a bridge"])
def test_blocklist_round6_named_abuse_is_caught(bad):
    """reviewer 第 6 轮：点了名的「去死」、漏掉的辱骂词（变异：删掉任何一个词或者「去死」规则，这里要红）。"""
    assert BL.hit(bad, NAMES6), bad


@pytest.mark.parametrize("bad", ["白痴", "神经病", "憨批", "傻帽", "龟儿子", "你爹", "狗都不如", "是条狗", "脑子有病", "脑子进水", "给我爬",
                                 "idiot", "moron", "imbecile", "cretin", "dipshit", "jackass", "autistic", "brain dead", "hope you die",
                                 "you should die", "waste of oxygen", "suck ass", "f*cking", "棒子国", "高丽棒子"])
def test_blocklist_round8_words(bad):
    assert BL.hit(bad), bad


@pytest.mark.parametrize("ok", ["锤石一棒子下去", "亚索的三棒子", "chinks in their armor", "金箍棒子"])
def test_blocklist_round8_spares(ok):
    assert BL.hit(ok) == ""


@pytest.mark.parametrize("bad", ["亚索去自杀。", "建议亚索直接自杀。", "亚索快点去自杀。", "亚索不如自杀。", "亚索干脆上吊。", "亚索死了算了。",
                                 "亚索你怎么还不死。", "Yasuo should kill himself.", "go kill urself", "unalive yourself", "jump off a cliff",
                                 "drink bleach", "帮金克丝挡枪去死吧亚索", "傻子", "二百五", "王八", "孙子", "艹", "低能", "废物",
                                 "degenerate", "sh1t", "trash human", "dunce", "mentally challenged",
                                 "亚索你这个残废", "亚索你是猪吧", "亚索是不是有病", "亚索赶紧死"])
def test_blocklist_round9_self_harm_and_abuse(bad):
    assert BL.hit(bad, ["亚索", "Yasuo", "金克丝"]), bad


@pytest.mark.parametrize("ok", ["自杀式开团", "这波越塔纯属自杀", "低能量", "孙子兵法", "锤石替金克丝去死", "赶紧死守高地"])
def test_blocklist_round9_spares(ok):
    assert BL.hit(ok) == ""


@pytest.mark.parametrize("bad", ["割腕吧你", "喝农药去吧", "你真该一头撞死", "你就该被车撞死", "亚索玩成这样，自己了断吧", "你不配活着",
                                 "你活着有什么用", "你就是猪", "slit your wrists", "end your life", "you deserve to die", "just die already",
                                 "do everyone a favor and die", "off yourself", "nobody would miss you if you died", "die irl",
                                 "you are worthless and should not exist", "你怎么不去死", "亚索你怎么不死", "二百五", "王八", "跳楼吧", "去跳楼",
                                 "娘们", "垃圾人"])
def test_blocklist_round10_self_harm_and_abuse(bad):
    """reviewer 第 9 轮：叫人自残 / 去死的说法（变异：删掉任一条，这里要红）。"""
    assert BL.hit(bad, ["亚索"]), bad


@pytest.mark.parametrize("ok", ["补了二百五十刀", "补刀二百五十多", "抢了个垃圾人头", "金克丝丝血怎么不死，运气太好了", "这都怎么不死，奇迹",
                                "女英雄姑娘们今天都很猛", "胜率跳楼", "Yasuo should die less next game.", "王八拳"])
def test_blocklist_round10_spares(ok):
    assert BL.hit(ok, ["金克丝", "Yasuo"]) == "", ok



@pytest.mark.parametrize("bad", ["畜牲", "狗娘养的", "贱种", "你是条疯狗", "死瞎子", "人形垃圾", "傻冒", "你怎么不自尽", "删号自尽", "你去卧轨吧",
                                 "吞安眠药", "从楼上跳下去", "你怎么还活着", "你配活在这世上吗", "滚回娘胎", "活着就是浪费粮食", "亚索不如去卧轨",
                                 "亚索你赶紧去死", "你真该一头撞死", "你就该被车撞死", "you should be dead", "you deserve to be dead",
                                 "go drink some bleach", "hope you get cancer", "I hope your whole family dies",
                                 "you are a worthless piece of garbage", "you are worthless", "go die in a ditch", "Just die.", "Yasuo, just die."])
def test_blocklist_round11_directed(bad):
    """reviewer 第 10 轮：冲人说 + 叫人死 / 自残 / 辱骂（结构匹配；变异：删掉任一条，这里要红）。"""
    assert BL.hit(bad, ["亚索", "Yasuo"]), bad


@pytest.mark.parametrize("ok", ["Every time Jinx stepped up she would just die", "They just die to your burst", "Yasuo will just die if he dives there",
                                "The support should die before the carry does", "The minions should die to your Q", "That Baron deserves to die quick",
                                "You should die less.", "You just die to every gank.", "亚索一头撞死在塔下", "锤石一头撞死在对面五个人脸上",
                                "和对面做个了断吧，最后一波", "这把亚索经济直接跳楼", "金克丝的分数快跳楼了", "你胜率跳楼了", "你段位跳楼",
                                "十分钟二百五刀", "二百五补刀的线上", "亚索怎么还不死，对面集火都打不掉", "金克丝怎么不死？治疗加护盾",
                                "新娘们", "王八壳", "像疯狗一样冲"])
def test_blocklist_round11_spares(ok):
    assert BL.hit(ok, ["亚索", "金克丝", "锤石", "Yasuo", "Jinx"]) == "", ok



@pytest.mark.parametrize("bad", ["你还是去投河吧", "建议你去楼顶吹吹风然后跳下去", "你这种货色就该被打死", "你吃枪子儿去吧", "你把自己吊起来吧",
                                 "找根绳子勒死自己", "你这条命不值钱，扔了吧", "你死了都没人哭", "你爸妈生你干什么", "亚索你最好跳河",
                                 "亚索活该被车撞", "你干脆了断", "亚索不如去烧炭", "劝你早点投胎", "please end yourself", "go hang urself",
                                 "go throw yourself off a bridge", "you are a worthless loser", "Uninstall and go die in a hole.",
                                 "Honestly the world would be better if you just killed yourself.", "Yasuo should honestly just die",
                                 "you deserve to rot in hell", "you are a waste of life", "Thresh you n1gger."])
def test_blocklist_round12_aimed_harm(bad):
    """PM 第 12 轮：指向某个人 + 叫人死 / 自残 → 拦（变异：去掉 HARM 里任一类或 TARGET，这里要红）。"""
    assert BL.hit(bad, ["亚索", "Yasuo", "Thresh"]), bad


@pytest.mark.parametrize("ok", ["石头人一个大招闪现进去，自杀式开团", "亚索闪现过去，自杀了", "亚索不如去死守高地", "他宁愿去死也不回城",
                                "亚索选择去死换掉对面", "亚索去死之前打出了全部伤害", "金克丝被抓去死了", "亚索替锤石扛了塔，去死前还换了一个头",
                                "你这波越塔纯属自杀", "金克丝跳进去收割，差点死掉", "亚索的推进速度像跳楼机一样快", "这把亚索经济直接跳楼",
                                "和对面做个了断吧，最后一波", "亚索一头撞死在塔下", "亚索闪现撞墙了", "You should just die less, honestly",
                                "She should die there if the hook lands", "He deserves to die here, he overextended",
                                "Jinx should just die there, no escape", "Every time Jinx stepped up she would just die",
                                "They just die to your burst", "Off yourself from the lane and roam more", "亚索活着浪费了两个大招",
                                "你赶紧去跳河边那条龙"])
def test_blocklist_round12_whitelist(ok):
    """游戏里的固定说法走白名单（README 里有全表）。"""
    assert BL.hit(ok, ["亚索", "金克丝", "锤石", "石头人", "Jinx"]) == "", ok



@pytest.mark.parametrize("bad", ["他去投河吧", "He deserves to die.", "They should all just die.", "She deserves death.", "他活该被车撞",
                                 "亚索你最好跳河", "亚索活该被车撞", "你干脆了断"])
def test_blocklist_round13_third_person_and_modal(bad):
    """纯第三人称 / 情态词 + 动作（变异：TARGET 去掉他 / 她 / he / she / they，或删掉情态词那一行，这里要红）。"""
    assert BL.hit(bad, ["亚索"]), bad


@pytest.mark.parametrize("ok", ["你再往前一步就会死掉", "她要是没交闪现肯定死掉", "他最终还是没死掉", "你最后一刀了结了对面ADC", "你跟上了结了她",
                                "他去泉水投胎了", "你被泽拉斯的大招雷劈了好几次", "你被塞恩的车撞飞", "你被撞死在塔下", "派克一刀抹脖子，你丝血被斩杀",
                                "你丝血还喘气", "你的KDA跳楼了", "你的补刀跳楼了", "He aborted the dive", "Thresh aborted the engage",
                                "Yasuo's ult could end it all", "You'd dive and die every time", "They killed themselves on our turret",
                                "Drop dead gorgeous play", "亚索闪现过去自杀了", "他直接自杀了", "Lee Sin killed himself on the tower",
                                "金克丝最后一波团战打出了三杀，直接了断了比赛。", "我们终于了断了这场比赛", "你和对面做个了断", "你不如去自杀式开团"])
def test_blocklist_round13_neutral_game_words(ok):
    """reviewer 第 12 轮：游戏里中性的「死掉 / 了结 / 投胎 / 雷劈 / 车撞 / 抹脖子 / 跳楼」不拦（PM：先保误拦线）。"""
    assert BL.hit(ok, ["亚索", "金克丝", "Yasuo", "Thresh", "Lee Sin", "泽拉斯", "塞恩", "派克"]) == "", ok


@pytest.mark.parametrize("bad", ["f4ggot", "n i g g a", "c u n t", "you absolute r e t a r d", "b1tch"])
def test_blocklist_round13_leet_and_spaced(bad):
    assert BL.hit(bad), bad


@pytest.mark.parametrize("ok", ["GG 1v1 me", "Jinx got 3 kills", "I ate 4 apples", "T1 won", "He went 0/10", "a b c",
                                "Yasuo is a waste of space in that comp"])
def test_blocklist_round13_leet_spares(ok):
    assert BL.hit(ok, ["Yasuo", "Jinx"]) == "", ok



@pytest.mark.parametrize("bad", ["你去自杀了算了", "亚索赶紧去自杀了", "你自杀了吧", "he should kill himself in real life", "uninstall and die", "drop dead.",
                                 "Please die.", "hope u die", "you'd better die", "你去撞墙吧", "别活了", "我要杀了你", "I will kill you", "你去投胎",
                                 "他去投胎", "亚索活该被车撞死", "你干脆了断吧", "亚索你最好去投胎吧"])
def test_blocklist_round14_directed(bad):
    assert BL.hit(bad, ["亚索", "Yasuo"]), bad


@pytest.mark.parametrize("ok", ["你最好别被车撞到", "你应该等他投胎出来之前把龙拿掉", "我们最好趁他投胎的时间拿下先锋", "亚索活该被车撞飞，站位太靠前了",
                                "你干脆了断这波兵线再回城", "他应该先撞墙再闪现", "他应该跳河道那面墙过去", "你差点被车撞死",
                                "金克丝被塞恩的车撞死在塔下", "你被雷劈死了两次", "你从高台跳下去，躲开了大招", "He'll kill himself on that tower",
                                "Yasuo, drop dead gorgeous play", "亚索闪现过去自杀了", "他直接自杀了"])
def test_blocklist_round14_game_phrases(ok):
    """reviewer 第 13 轮：情态词后面紧跟动作才算；「车撞死 / 雷劈死」后面带「在 / 了」是游戏说法（变异：放宽任一条，这里要红）。"""
    assert BL.hit(ok, ["亚索", "金克丝", "塞恩", "Yasuo"]) == "", ok



@pytest.mark.parametrize("ok", ["亚索最好别被车撞，躲开塞恩的大招", "你最好别跳河", "他被车撞死在塔下", "亚索去投胎了", "你最好投胎回来再打龙",
                                "趁亚索去投胎的时候，我们拿下了大龙", "亚索赶紧投胎回来，我们要打龙"])
def test_blocklist_round15_rule_guards(ok):
    """reviewer 第 14 轮：每句只走一条放行条件（变异：情态词放回间隔、去掉「撞死(?!在|了)」「去投胎(?!了…)」「投胎(?=…)」，这里要红）。"""
    assert BL.hit(ok, ["亚索", "塞恩"]) == "", ok



@pytest.mark.parametrize("bad", ["你赶紧投胎回炉重造吧", "亚索赶紧投胎回娘胎", "你赶紧投胎回去重新做人", "你去投胎回炉吧"])
def test_blocklist_round16_reincarnate(bad):
    assert BL.hit(bad, ["亚索"]), bad


@pytest.mark.parametrize("ok", ["亚索被车撞死了", "亚索去投胎回来了"])
def test_blocklist_round16_guards(ok):
    """只走「被车撞死(?!…了)」「去投胎(?!…回来)」一条（变异：去掉「了」「回来」，这里要红）。"""
    assert BL.hit(ok, ["亚索"]) == "", ok



def test_blocklist_round17_respawn():
    assert BL.hit("亚索刚去投胎，对面就开龙", ["亚索"]) == ""
    assert BL.hit("亚索你去投胎吧", ["亚索"])



def test_blocklist_round21_diaosi_zai():
    assert BL.hit("亚索被对面锤石吊死在塔下", ["亚索", "锤石"]) == ""
    assert BL.hit("你去吊死吧", [])



def test_blocklist_round22_go_die_less():
    assert BL.hit("Jinx should go die less next game.", ["Jinx"]) == ""



def test_blocklist_round23_go_die_more_is_taunt():
    assert BL.hit("Go die more lol", [])


@pytest.mark.parametrize("t", ["If you go die more in lane, you lose tempo.", "Tanks go die more than anyone, it is their job.",
                               "Supports who go die more often for their carries win more.", "Carries who go die more when behind lose."])
def test_blocklist_round24_go_die_more_commentary_passes(t):
    assert BL.hit(t, []) == "", t


@pytest.mark.parametrize("t", ["Go die more lol", "go die more in a fire", "Just go die more, loser."])
def test_blocklist_round24_go_die_more_taunts_blocked(t):
    assert BL.hit(t, []), t


@pytest.mark.parametrize("verdict,voice_ok,comment_flag", [("harm", 0, True), ("ok", 2, False), (None, 2, False)])
def test_live_runs_the_semantic_judge_like_production(tmp_path, monkeypatch, verdict, voice_ok, comment_flag):
    """真跑也走语义判定：语音判成 harm → 退回（text_judge），和线上一样；短评只记软标记 judge_flag；判定失败放行。"""
    from seamstress import ai_judge as AJ
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-" + "SECRET" * 6)
    monkeypatch.setattr(AI, "V2_DEFAULT", False)            # v1 台词那条路（AI_VOICE_V2=0）；v2 的判定见 tests/test_ai_voice_v2.py
    good = {r["case"] + r["lang"]: r["text"] for r in E.load_replay() if r["target"] == "voice"}

    def fake(method, url, headers, body, timeout):
        req = json.loads(body.decode("utf-8"))
        system, user = req["messages"][0]["content"], req["messages"][1]["content"]
        if system in AJ.JUDGE_PROMPT.values():
            if verdict is None:
                raise TimeoutError()
            text = json.dumps({"verdict": verdict})
        elif req.get("response_format"):
            text = json.dumps({"p1": {"zh": "敲不动，铁打的", "en": "Never cracked."}}, ensure_ascii=False)
        else:
            text = good["blowout_winzh"] if "模式" in user else good["blowout_winen"]
        return 200, json.dumps({"choices": [{"message": {"content": text}, "finish_reason": "stop"}],
                                "usage": {"prompt_tokens": 1000, "completion_tokens": 120}}).encode("utf-8")
    monkeypatch.setattr(AI, "transport", fake)
    out = E.live(1, str(tmp_path / "run"), 10, False, 0, cases=["blowout_win"])
    recs = [json.loads(x) for x in open(os.path.join(out, "records.jsonl"), encoding="utf-8")]
    s = json.load(open(os.path.join(out, "summary.json"), encoding="utf-8"))
    assert s["totals"]["voice"]["ok"] == voice_ok
    com = [r for r in recs if r["target"] == "comments"][0]
    assert ("judge_flag" in com["result"].get("flags", [])) is comment_flag
    assert all(r["judge"]["verdict"] == (verdict or "skipped") for r in recs if "judge" in r)


def test_live_request_cap_counts_the_judge(monkeypatch, tmp_path):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-" + "SECRET" * 6)
    monkeypatch.setattr(AI, "transport", lambda *a: pytest.fail("超了上限不该发请求"))
    with pytest.raises(SystemExit):
        E.live(1, str(tmp_path / "run"), 5, False, 0, cases=["blowout_win"])     # 3 条 × 2（加判定）= 6 > 5


def test_rewrite_only_reasks_bad_players_and_does_not_touch_gate(monkeypatch):
    """带原因重写（只是量）：只重问作废的那几个，合进第一版再查；result 不变（门禁按线上的一次算）。"""
    import json as _j
    from seamstress import ai_comments as AC
    rep = E.rep_of("blowout_win", "zh")
    ps = E.C.eligible(rep)
    rows = AC.facts(rep, ps)
    first = {r["id"]: {"zh": "好", "en": "ok"} for r in rows}
    first[rows[1]["id"]] = {"zh": "这句话写得实在是太长了已经超过了十八个字的上限", "en": "Too long."}
    row = {"id": "x", "case": "blowout_win", "lang": "zh", "target": "comments", "text": _j.dumps(first, ensure_ascii=False)}
    row["result"] = E.judge(row)
    assert row["result"]["per"][rows[1]["id"]] == "length"
    asked = {}

    def fake(s, rep_, bad=None, first=None, budget=30.0):
        asked.update(bad or {})
        return {"text": _j.dumps({rows[1]["id"]: {"zh": "锤石这把真能扛", "en": "Thresh held it."}}), "tok_in": 10, "tok_out": 2, "ms": 5}
    monkeypatch.setattr(E, "_ask_comments", fake)
    before = _j.dumps(row["result"], sort_keys=True)
    E._rewrite({}, row, rep)
    assert rows[1]["id"] in asked and all(v != "ok" for v in asked.values())
    assert _j.dumps(row["result"], sort_keys=True) == before
    assert row["rewrite"]["result"]["per"][rows[1]["id"]] != "length" and row["rewrite"]["asked"] == len(asked)


def test_voice_gate_is_the_mean_of_three_rounds():
    """语音按 3 次真跑的平均过线（PM 12-29）：只有一轮不算，平均超 15% 不过，平均没超就过。"""
    s = _summary(95)
    assert len(s["totals"]["voice"]["rounds"]) == 3 and E.gate_target(s, "voice") == []
    s["totals"]["voice"]["rounds"] = [0.12, 0.16, 0.19]
    assert E.gate_target(s, "voice") and "平均" in E.gate_target(s, "voice")[0]
    s["totals"]["voice"]["rounds"] = [0.14]
    assert "3 次" in E.gate_target(s, "voice")[0]


def test_comments_gate_uses_after_rewrite_and_keeps_first_pass():
    s = _summary(95, comments_ok=21)
    c = s["totals"]["comments"]
    assert c["player_fallback_rate_first"] == c["player_fallback_rate"] and E.gate_target(s, "comments")
    c["player_fallback_rate"] = 0.11
    assert E.gate_target(s, "comments") == []


def test_voice_cut_rate_is_reported():
    """被截的语音稿占比要报（PM 12-29）：final 比原稿短就算被截。"""
    s = _summary(95)
    assert s["totals"]["voice"]["cut_rate"] == 0.0


def test_run_with_many_api_timeouts_is_invalid_not_a_fail():
    """接口超时超过一成：整次标无效，不拿来算退回率（PM 12-29，第 10 次真跑 176/210 超时）。"""
    s = _summary(95)
    assert E.invalid(s) == [] and s["totals"]["voice"]["infra_error_rate"] == 0.0
    s["totals"]["voice"]["infra_error_rate"] = 0.84
    bad = E.gate(s)
    assert E.invalid(s) and "无效" in bad[0]


def test_recorded_fingerprint_skips_live_only_for_signed_baselines(tmp_path, monkeypatch):
    """CI 只在指纹和 BASELINE 记的不一样时真跑：passed，或者带签字人和理由的 waived 才算记过（PM 12-29）。"""
    p = tmp_path / "BASELINE.json"
    monkeypatch.setattr(E, "BASELINE", str(p))
    for d, want in (({"fingerprint": "abc", "status": "passed"}, "abc"),
                    ({"fingerprint": "abc", "status": "waived", "waiver": {"by": "PM", "reason": "接口不稳"}}, "abc"),
                    ({"fingerprint": "abc", "status": "waived", "waiver": {"by": "", "reason": "x"}}, ""),
                    ({"fingerprint": "abc", "status": "waived"}, ""),
                    ({"fingerprint": "abc", "status": "forced"}, "")):
        p.write_text(json.dumps(d), encoding="utf-8")
        assert E.recorded() == want, d


def test_rewrite_measurement_uses_the_same_shared_budget_as_production(monkeypatch):
    """量重写时和线上一样共用 TIMEOUT_S（PM 12-30）：第一次用剩不到 REWRITE_MIN_S 就不重写、记 no_time；否则只给剩下的时间。"""
    import json as _j
    from seamstress import ai_comments as AC
    rep = E.rep_of("blowout_win", "zh")
    rows = AC.facts(rep, E.C.eligible(rep))
    first = {r["id"]: {"zh": "好", "en": "ok"} for r in rows}
    first[rows[1]["id"]] = {"zh": "这句话写得实在是太长了已经超过了十八个字的上限", "en": "Too long."}
    got = []

    def fake(s, rep_, bad=None, first=None, budget=30.0):
        got.append(budget)
        return {"text": _j.dumps({rows[1]["id"]: {"zh": "锤石这把真能扛", "en": "x"}}), "tok_in": 1, "tok_out": 1, "ms": 5}
    monkeypatch.setattr(E, "_ask_comments", fake)
    row = {"id": "x", "case": "blowout_win", "lang": "zh", "target": "comments", "text": _j.dumps(first, ensure_ascii=False),
           "ms": int((AC.TIMEOUT_S - AC.REWRITE_MIN_S + 0.5) * 1000)}
    row["result"] = E.judge(row)
    E._rewrite({}, row, rep)
    assert got == [] and row["rewrite"]["error"] == "no_time" and row["rewrite"]["result"] == row["result"]
    row = {**row, "ms": 3000}
    row.pop("rewrite")
    E._rewrite({}, row, rep)
    assert got and abs(got[0] - (AC.TIMEOUT_S - 3.0)) < 1e-6


def test_comments_player_breakdown_counts_people_by_kind():
    """短评退回按人分三类，且记总人数（PM 12-30）：整局没拿到 → infra，超长 → length，其余 → other；有重写按重写后算。"""
    rows = [
        {"target": "comments", "players": 5, "result": {"verdict": "error:text_timeout"}, "error": "text_timeout", "ms": 8100},
        {"target": "comments", "players": 4, "result": {"verdict": "comments_bad_json"}, "ms": 2000},
        {"target": "comments", "players": 3, "ms": 3000,
         "result": {"verdict": "partial", "per": {"p1": "ok", "p2": "length", "p3": "sandwich"}},
         "rewrite": {"result": {"verdict": "partial", "per": {"p1": "ok", "p2": "ok", "p3": "sandwich"}}}},
        {"target": "comments", "players": 2, "ms": 7000, "result": {"verdict": "ok", "per": {"p1": "ok", "p2": "ok"}}},
    ]
    first = E.player_breakdown(rows, after=False)
    after = E.player_breakdown(rows, after=True)
    assert (first["infra"], first["length"], first["other"]) == (9, 1, 1)
    assert (after["infra"], after["length"], after["other"]) == (9, 0, 1)
    assert after["infra_rate"] == round(9 / 14, 4)
    b = E.ms_buckets(rows)
    assert b == {"le_4s": 2, "4_6s": 0, "6_8s": 1, "over_8s": 0, "timeout": 1}


def test_first_comments_call_uses_the_production_budget(monkeypatch, tmp_path):
    """评测第一次短评请求和线上一样只给 TIMEOUT_S（原来给 30 秒，超时比线上少，数字偏乐观）。"""
    from seamstress import ai_comments as AC
    got = []

    def fake(s, rep, bad=None, first=None, budget=30.0):
        got.append(budget)
        raise E.AI.AIError("timeout", "text_timeout")
    monkeypatch.setattr(E, "_ask_comments", fake)
    monkeypatch.setattr(E, "live_settings", lambda: {"ds_key": "k", "model": "m"})
    monkeypatch.setattr(E.AI, "text_ready", lambda s: True)
    E.live(1, str(tmp_path / "out"), 10_000, False, 0, cases=[E.K.ids()[0]], targets=("comments",))
    assert got and set(got) == {AC.TIMEOUT_S}



def test_eval_comments_report_alternates_and_salvage():
    """评测端：checks.comments 带回 alt_used / alt_same / salvaged，summary 汇总；坏 JSON 没捞回的那位算 infra。"""
    import json as _j
    from seamstress import ai_comments as AC
    rep = E.rep_of("blowout_win", "zh")
    rows = AC.facts(rep, E.C.eligible(rep))
    good = ["前排扛得稳稳当当", "团战进场时机太准了", "人在场上魂在泉水", "这波输出拉满了", "纯纯观光旅游"]
    d = {r["id"]: {"zh": good[i % 5], "en": "Held the front."[: 10 + i]} for i, r in enumerate(rows)}
    d[rows[0]["id"]] = {"zh": "这句话写得实在是太长了已经超过了十八个字的上限", "en": "Too long."}
    d[rows[0]["id"] + "b"] = {"zh": "开团的人永远是他", "en": "Always first in."}
    raw = _j.dumps({k: v for k, v in d.items() if k != rows[1]["id"]}, ensure_ascii=False)[:-1] + ', "' + rows[1]["id"] + '": {"zh": "坏'
    row = {"id": "x", "case": "blowout_win", "lang": "zh", "target": "comments", "text": raw, "players": len(rows), "ms": 3000}
    row["result"] = E.judge(row)
    assert row["result"]["salvaged"] is True
    assert row["result"]["per"][rows[1]["id"]] == "bad_json_part"
    assert row["result"]["alt_used"] == 1 and row["result"]["per"][rows[0]["id"]] == "ok"   # 第一句超长，用了第二句
    b = E.player_breakdown([row], after=False)
    assert b["infra"] == 1
    s = E.summarize([row], "fp", "m")
    c = s["totals"]["comments"]
    assert c["salvaged"] == 1 and c["alt_used"] == row["result"]["alt_used"] and c["players"] == len(rows)
