"""U2 回顾页构件（ui/recap.js，D.7）+ index.html api() 的 {code, extra}：gate U1 条件 2 / 3 / 5 / 6 / 7。

recap.js 加载时不碰 DOM，所以用 node 在 vm 沙箱里载入它，直接取导出与纯函数（norm / sixTop / fmt）。"""
import json
import os
import re
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from seamstress import postgame as P     # noqa: E402
from tests import i18n_util as IU         # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UI = os.path.join(ROOT, "seamstress", "ui")
RECAP_JS = os.path.join(UI, "recap.js")
INDEX = os.path.join(UI, "index.html")
NODE = shutil.which("node")
need_node = pytest.mark.skipif(not NODE, reason="node 不可用")

COMPONENTS = ["fmt", "resultBar", "teamCompare", "trend", "sixCells", "posIcon", "radar", "scoreboard"]
# D.7 签名：(容器, 数据, 选项)；radar(svg, series, opts)；posIcon(pos)；sixCells(el, ranks, opts)
ARITY = {"resultBar": 2, "teamCompare": 2, "trend": 2, "sixCells": 2, "posIcon": 1, "radar": 2, "scoreboard": 2,
         "renderRecap": 2}


def _src(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def _node(script, *args):
    # 60 秒：Windows runner 上 node 冷启动偶尔很慢（5163fd7 那次 CI 超过 30 秒，之前之后同一测试都在 1 秒内过），不是脚本本身的问题
    out = subprocess.run([NODE, "-e", script, *args], capture_output=True, text=True, timeout=60, check=True).stdout
    return json.loads(out)


_LOAD = r"""
const fs = require('fs'), vm = require('vm');
const ctx = {window: {}}; vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), ctx);
const R = ctx.window.RECAP, input = JSON.parse(process.argv[2] || 'null');
"""


@need_node
def test_recap_exports_and_signatures():
    out = _node(_LOAD + r"""
process.stdout.write(JSON.stringify({
  keys: Object.keys(R), arity: Object.fromEntries(Object.entries(R).filter(([k, v]) => typeof v === 'function').map(([k, v]) => [k, v.length])),
  fmt: Object.keys(R.fmt), same: ctx.window.renderRecap === R.renderRecap}));""", RECAP_JS)
    for k in COMPONENTS + ["renderRecap", "RADAR_STYLE", "norm", "names"]:
        assert k in out["keys"], k
    assert out["same"], "window.renderRecap 必须就是 RECAP.renderRecap"
    for k, n in ARITY.items():
        assert out["arity"][k] >= n, (k, out["arity"][k])
    for k in ("num", "big", "pct", "dur"):
        assert k in out["fmt"], k


def test_index_calls_only_render_recap():
    s = _src(INDEX)
    assert '<script src="recap.js"></script>' in s
    # 2.0.2 起名人堂那一局由 stitchwork.js（U4 针织成就页）渲染；两处合起来仍只经 renderRecap
    sw = _src(os.path.join(UI, "stitchwork.js"))
    assert "renderRecap(" in s + sw
    used = set(re.findall(r"\bRECAP\.([A-Za-z_]+)", s + sw))
    assert used <= {"names", "onTitle"}, f"index.html 只能经 renderRecap 渲染（只允许设钩子）：{used}"
    for old in ("sixCard", "sixChips", "SIX_KEYS", "function sixName"):
        assert old not in s, old


def test_recap_js_rules():
    s = _src(RECAP_JS)
    assert "infinite" not in s
    assert "setInterval" not in s
    for tok in ("--ribbon", "--panel"):
        assert tok not in s, tok
    assert "dash" not in s.split("= /*parity*/")[1].split("/*end*/")[0].replace("grid_dash", "")


@need_node
def test_recap_i18n_keys_in_all_languages():
    s = _src(RECAP_JS)
    keys = set(re.findall(r"['\"]((?:rc|bet_mkt)_[a-z0-9_]+)['\"]", s))
    assert len(keys) > 20
    langs = IU.load_keys()
    for lang in ("zh", "en", "es", "ja", "ko"):
        missing = keys - langs[lang]
        assert not missing, (lang, sorted(missing))


@need_node
def test_recap_norm_matches_postgame():
    rep = P.sample_report()
    top = P.six_top(rep)
    ps = [{"six": dict(p.six or {})} for p in rep.players]
    js = _node(_LOAD + r"""
const top = R.sixTop(input, R.AXES8);
process.stdout.write(JSON.stringify({top, n: input.map(p => R.norm(p, top, undefined, R.AXES8, 100)),
                                     old: input.map(p => R.norm(p, top, undefined, R.AXES8))}));""", RECAP_JS, json.dumps(ps))
    for k in P.SIX:
        assert js["top"][k] == pytest.approx(float(top.get(k, 0) or 0)), k
    for p, n, o in zip(rep.players, js["n"], js["old"]):
        assert n == pytest.approx(P.six_norm(p, top)), p.name                    # 八维评分：分数 / 100
        assert o == pytest.approx(P.six_norm(p, top, scale=0)), p.name           # 旧记录：全场最高
    # 全场为 0 的轴画 0；最小半径 0.06
    zero = _node(_LOAD + r"""
const list = [{six: {kda: 10, dmg: 0}}, {six: {kda: 0, dmg: 0}}];
process.stdout.write(JSON.stringify(list.map(p => R.norm(p, R.sixTop(list)))));""", RECAP_JS)
    assert zero[0][:2] == [1, 0] and zero[1][0] == pytest.approx(0.06)


@need_node
def test_recap_fmt():
    out = _node(_LOAD + r"""
process.stdout.write(JSON.stringify([R.fmt.num(45012), R.fmt.big(45012), R.fmt.big(980)]));""", RECAP_JS)
    assert out == ["45,012", "45.0k", "980"]


_API = r"""
const fs = require('fs'), vm = require('vm');
const html = fs.readFileSync(process.argv[1], 'utf8');
const m = html.match(/const ERR_KEYS[^\n]*\n/), a = html.match(/class ApiError[\s\S]*?\nasync function api[\s\S]*?\n}\n/);
const ctx = {LANG: 'en', t: k => 'T:' + k, out: [], done: o => process.stdout.write(JSON.stringify(o))}; vm.createContext(ctx);
ctx.fetch = async (url, o) => ({json: async () => JSON.parse(process.argv[2])[url.slice(5)]});
vm.runInContext(m[0] + a[0] + `
(async () => {
  for (const n of ['ok', 'bad', 'plain', 'bare']) {
    try { out.push({n, data: await api(n)}); }
    catch (e) { out.push({n, msg: e.message, code: e.code, extra: e.extra, isErr: e instanceof Error, name: e.name}); }
  }
})().then(() => done(out));`, ctx);
"""


@need_node
def test_api_throws_code_extra():
    resp = {"ok": {"ok": True, "data": {"x": 1}},
            "bad": {"ok": False, "error": "bad_link", "extra": {"url": "u"}},
            "plain": {"ok": False, "error": "insufficient_coins", "extra": {"need": 5}},
            "bare": {"ok": False}}
    out = {r["n"]: r for r in _node(_API, INDEX, json.dumps(resp))}
    assert out["ok"]["data"] == {"x": 1}
    # 调用方行为不变：message 与旧实现一样（ERR_KEYS 里的翻译，其余原样，没有就是 'error'）
    assert out["bad"]["msg"] == "T:bad_link" and out["bad"]["code"] == "bad_link" and out["bad"]["extra"] == {"url": "u"}
    assert out["plain"]["msg"] == "insufficient_coins" and out["plain"]["extra"] == {"need": 5}
    assert out["bare"]["msg"] == "error" and out["bare"]["code"] == "error" and out["bare"]["extra"] == {}
    assert all(out[k]["isErr"] for k in ("bad", "plain", "bare"))


# ---------------------------------------------------------------- U2 r2（Amendment 7 / gate U2）：用一个极小的假 DOM 在 node 里跑构件
_FAKE_DOM = r"""
const fs = require('fs'), vm = require('vm');
class N {
  constructor(tag) { this.tagName = tag; this.children = []; this.attrs = {}; this.style = {setProperty() {}}; this._cls = new Set(); this.textContent = ''; this.hidden = false; }
  set className(v) { this._cls = new Set(String(v).split(/\s+/).filter(Boolean)); } get className() { return [...this._cls].join(' '); }
  get classList() { const c = this._cls; return {add: (...x) => x.forEach(y => c.add(y)), contains: x => c.has(x), remove: x => c.delete(x)}; }
  setAttribute(k, v) { this.attrs[k] = String(v); if (k === 'class') this.className = v; } getAttribute(k) { return this.attrs[k] ?? null; } removeAttribute(k) { delete this.attrs[k]; }
  append(...xs) { for (const x of xs) this.children.push(typeof x === 'string' ? Object.assign(new N('#text'), {textContent: x}) : x); }
  appendChild(x) { this.append(x); return x; } addEventListener() {} replaceChildren() { this.children = []; }
  get firstChild() { return this.children[0] || null; }
  all() { return [this, ...this.children.flatMap(c => c.all ? c.all() : [])]; }
  text() { return this.textContent + this.children.map(c => c.text ? c.text() : '').join(''); }
}
const document = {createElement: t => new N(t), createElementNS: (ns, t) => new N(t), createTextNode: t => Object.assign(new N('#text'), {textContent: t})};
const badges = [];
const ctx = {window: {BADGE: {el: o => { badges.push(o); return new N('span'); }}}, document, LANG: 'en', t: (k, v) => k + (v ? JSON.stringify(v) : '')};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), ctx);
const R = ctx.window.RECAP, input = JSON.parse(process.argv[2] || 'null');
const byCls = (root, c) => root.all().filter(n => n._cls && n._cls.has(c));
"""


@need_node
def test_r2_pos_icon_is_text_label():
    out = _node(_FAKE_DOM + r"""
const r = ['TOP', 'JUNGLE', 'MIDDLE', 'BOTTOM', 'UTILITY', ''].map(p => { const e = R.posIcon(p); return [e.tagName, e.textContent, e.title || '']; });
process.stdout.write(JSON.stringify(r));""", RECAP_JS)
    assert [x[0] for x in out] == ["span"] * 6                                   # 不再是 SVG（Amendment 7 / gate U2 第 6 条）
    assert [x[1] for x in out[:5]] == ["rc_pos_s_top", "rc_pos_s_jg", "rc_pos_s_mid", "rc_pos_s_bot", "rc_pos_s_sup"]
    assert out[0][2] == "rc_pos_top" and out[5][1] == ""


@need_node
def test_r2_fmt_clock():
    out = _node(_LOAD + r"""process.stdout.write(JSON.stringify([Object.keys(R.fmt), R.fmt.clock(65), R.fmt.clock(1394)]));""", RECAP_JS)
    assert "clock" in out[0] and out[1:] == ["1:05", "23:14"]


@need_node
def test_r2_undiscovered_hidden_title_is_locked_without_crest():
    """Tester M1 / Amendment 7 / gate U2 第 8 条：我没发现的隐藏称号 = locked、family null，tooltip"未发现的隐藏称号"。"""
    out = _node(_FAKE_DOM + r"""
ctx.HOF = {hidden: [{id: 'vampire', en: 'Night Owl', zh: '夜猫', rarity: 'gold'}]};
vm.runInContext('var HOF = ' + JSON.stringify(ctx.HOF), ctx);
const a = R.hiddenBadge('vampire', {me: false}), b = R.hiddenBadge('never_seen', {me: false});
process.stdout.write(JSON.stringify({badges, la: a.lab, lb: b.lab}));""", RECAP_JS)
    known, unknown = out["badges"]
    assert known["state"] == "unlocked" and known["family"] == "vampire" and out["la"] == "Night Owl"
    assert unknown["state"] == "locked" and unknown["family"] is None and not unknown.get("hidden")
    assert out["lb"] == "rc_hidden_unknown"


def _game(arena):
    mk = lambda n, mvp=False, me=False: {"name": n, "pid": n, "mvp": mvp, "me": me, "k": 1, "d": 1, "a": 1, "dmg": 100,
                                       "six": {}, "ranks": {"kda": 2, "dmg": 1, "tank": 3, "farm": 5, "cc": 9, "vision": 10}}
    if arena:
        teams = [{"team": 100 * (i + 1), "mine": i == 0, "win": i == 0, "players": [mk(f"p{i}a", True, i == 0), mk(f"p{i}b")]} for i in range(8)]
        return {"mode": "CHERRY", "teams": teams}
    return {"mode": "CLASSIC", "teams": [{"team": 100, "mine": True, "win": True, "players": [mk("a", True, True), mk("b")]},
                                         {"team": 200, "mine": False, "win": False, "players": [mk("c", True), mk("d")]}]}


@need_node
@pytest.mark.parametrize("arena", [False, True])
def test_r2_crowns(arena):
    """Tester M5：普通对局 = 胜方金冠 + 败方银冠；斗魂竞技场只有我的小队 MVP 一顶金冠（记录没给 six.mvp_enemy）。"""
    out = _node(_FAKE_DOM + r"""
const sb = R.scoreboard(null, input, {});
const crowns = sb.all().filter(n => n._cls.has('rc-crown')).map(n => n.className);
const six = sb.all().filter(n => n._cls.has('c') && n._cls.has('r2')).length;
process.stdout.write(JSON.stringify({crowns, six}));""", RECAP_JS, json.dumps(_game(arena)))
    if arena:
        assert out["crowns"] == ["rc-crown mvp"]
    else:
        assert sorted(out["crowns"]) == ["rc-crown lose", "rc-crown mvp"]


def test_r2_team_tokens_and_rank_colours():
    """Amendment 7 / gate U2 第 2 条：我方 = 格温蓝 70% 实线；六维 2–3 名不用金。"""
    s = _src(INDEX)
    assert "--team-us:color-mix(in srgb,var(--gwen) 70%,var(--bg))" in s
    assert "--team-them:color-mix(in srgb,var(--danger) 70%,var(--bg))" in s
    js = _src(RECAP_JS)
    r2 = re.search(r"\.rc-six \.c\.r2\{([^}]*)\}", js).group(1)
    assert "gold" not in r2 and "var(--silver)" in r2
    assert "rc-stitch" in js and "pin" not in re.findall(r"class: '([a-z-]+)'", js)       # 折页不再用别针（别针 = 欠款）
    for rule in re.findall(r"\{[^{}]*--team-us[^{}]*\}", js):
        assert "dasharray" not in rule and "dashed" not in rule, rule                  # 我方只用实线
