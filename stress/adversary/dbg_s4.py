"""S4 诊断：打印第二次选人里每 0.5 秒的小窗状态（复现 S4 用；不是测试文件）。"""
import os, sys, time, types
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
import pathlib, tempfile
from seamstress import bets_mini as BM
from seamstress.miniwin import Rect
from tests import mini_fakes as F
from test_party import Cli, MockRelay, p2_ready, open_round, all_phase

class MP:
    def setitem(self, d, k, v): d[k] = v
    def setattr(self, o, k, v): setattr(o, k, v)
tmp = pathlib.Path(tempfile.mkdtemp())
r = MockRelay(); url = r.start()
w = {"members": ["Ann", "Bob"]}
a, b = Cli(url, "Ann", tmp, w), Cli(url, "Bob", tmp, w)
assert p2_ready([a, b])
made = F.install(MP())
BM.config_mod.save_settings = lambda *x, **k: None
a.cfg.general.update(bets_mini=True)
app = types.SimpleNamespace(cfg=a.cfg, url="http://x/", window_ok=True, browser_mode=False, party=a.p)
m = BM.BetsMini(app, a.p, note_dir=str(tmp))
m.screens_fn = lambda: [Rect(0, 0, 1920, 1040)]; m.client_fn = lambda: None
open_round([a, b]); m.on_phase("ChampSelect")
assert F.wait_until(lambda: m.win is not None, 3); m._on_loaded()
m.stage("dmg", 10)
mode = sys.argv[1] if len(sys.argv) > 1 else "game"
m.on_phase("GameStart")
print("after GameStart closing=", m.closing)
m.on_phase("Lobby"); all_phase([a, b], "Lobby"); time.sleep(0.3)
rnd = open_round([a, b]); print("new round", rnd, "bet_state", a.p.bet_state())
m.on_phase("ChampSelect")
for i in range(14):
    t = m._arm_thread
    print(f"t={i*0.5:.1f} win={m.win is not None} closing={m.closing!r} phase={m.phase} want={m.want_open()} arm_alive={t.is_alive() if t else None} bet_state={a.p.bet_state()}")
    time.sleep(0.5)
m.shutdown(); a.stop(); b.stop()
