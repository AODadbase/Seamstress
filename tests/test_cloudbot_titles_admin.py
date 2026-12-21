"""离线称号申诉脚本（cloudbot/titles_admin.py）：诊断码必须属于这个 Riot 账号才会锁；格式不对 / 账号不存在 / 对不上一律不发请求。"""
import pytest

from cloudbot import titles_admin as T
from seamstress.friends import pid as pid_of

KH = "ab" * 32


class Riot:
    def __init__(self, accounts):
        self.accounts, self.calls = accounts, []

    def account(self, name, tag):
        self.calls.append((name, tag))
        return self.accounts.get(f"{name}#{tag}".lower())


def go(name, tag, code, lock=False, accounts=None, post_ret=(200, {"ok": True, "locked": True})):
    sent, said = [], []
    rc = T.run(name, tag, code, lock, Riot(accounts if accounts is not None else {"sona#na1": {"puuid": "puuid-sona"}}),
               lambda p, b: sent.append((p, b)) or post_ret, said.append)
    return rc, sent, " ".join(said)


def test_matching_code_is_locked_to_the_owner():
    code = pid_of("puuid-sona") + "." + KH
    assert go("Sona", "NA1", code)[0:2] == (0, [])                                    # 只核对：不发请求
    rc, sent, said = go("Sona", "#NA1", code.upper(), lock=True)
    assert rc == 0 and sent == [("/cloud/titles/clear", {"pid": pid_of("puuid-sona"), "kh": KH})] and "已锁给他" in said


def test_someone_elses_pid_is_refused():
    rc, sent, said = go("Sona", "NA1", pid_of("puuid-faker") + "." + KH, lock=True)
    assert rc == 4 and sent == [] and "对不上" in said


@pytest.mark.parametrize("code", ["", "abc", pid_of("puuid-sona"), pid_of("puuid-sona") + "." + "z" * 64,
                                  pid_of("puuid-sona") + KH, pid_of("puuid-sona") + "." + KH[:-1]])
def test_bad_codes(code):
    rc, sent, _ = go("Sona", "NA1", code, lock=True)
    assert rc == 2 and sent == []


def test_unknown_account_and_relay_errors():
    code = pid_of("puuid-sona") + "." + KH
    assert go("Nobody", "NA1", code, lock=True)[0:2] == (3, [])
    rc, sent, said = go("Sona", "NA1", code, lock=True, post_ret=(403, {"error": "forbidden"}))
    assert rc == 5 and len(sent) == 1 and "403" in said


def test_main_needs_env(monkeypatch, capsys):
    for k in ("RELAY_URL", "CLOUD_SECRET", "RIOT_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    assert T.main(["Sona", "NA1", "x"]) == 2 and "缺" in capsys.readouterr().out
    assert T.main(["only-one"]) == 2
