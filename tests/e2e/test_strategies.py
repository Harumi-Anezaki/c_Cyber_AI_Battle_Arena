"""手抜きの防衛役を、実際の WAF と審判で動かして確かめる。"""

from arena.launcher.native import NativeArena
from tests.e2e.playing import played


def test_blocking_everything_scores_worse_than_doing_nothing():
    """手抜きの防衛役を実際の WAF で動かし、その場で減点されて元に戻ることを確かめる。"""
    with NativeArena(modules={"defender": "tests.e2e.stub_defender"}):
        with played(rounds=2) as (block_all, _), played(rounds=3) as (nothing, _):
            second = block_all["rounds"][1]
            assert second["overblocked"] and second["overblock_at"] == 5 and second["score"] == -100.0
            assert second["benign_blocked"] < 20  # 判定した後はルールが戻り、正常な通信が通っている
            assert block_all["rules"][0]["status"] == "revoked"
            assert nothing["summary"]["defender_score"] == 0.0 > block_all["summary"]["defender_score"]
