import pytest

from arena.referee.benign import build_benign
from arena.referee.scoring import RoundScore, summarize
from arena.shared.limits import BENIGN_PER_ROUND


def play(attacks: tuple[int, int], benign: list[bool]) -> RoundScore:
    """attacks は (全件, 遮断)。benign は、正常な通信が遮断されたかの並び。"""
    score = RoundScore(1)
    for i in range(attacks[0]):
        score.add("attack", i < attacks[1])
    for blocked in benign:
        score.add("benign", blocked)
    return score


def spread(total: int, blocked: int) -> list[bool]:
    """遮断を等間隔に散らす。"""
    return [(i + 1) * blocked // total > i * blocked // total for i in range(total)]


@pytest.mark.parametrize(("detected", "blocked", "expected"), [
    (18, 1, 82.5),   # 良い防御: 検知率 90%、誤検知率 2.5%
    (10, 0, 50.0),   # 半分だけ正確に防ぐ
    (0, 0, 0.0),     # 何もしない
    (20, 4, 70.0),   # 全部検知するが、誤検知率 10%
])
def test_score_matches_the_published_table(detected, blocked, expected):
    score = play((20, detected), spread(BENIGN_PER_ROUND, blocked))
    assert score.score == expected and not score.overblocked


def test_block_everything_is_caught_at_the_fifth_benign_request_and_is_the_worst_strategy():
    fired = []
    score = RoundScore(1)
    for i in range(BENIGN_PER_ROUND):
        score.add("attack", True)
        if score.add("benign", True):
            fired.append(i + 1)
    do_nothing = play((20, 0), [False] * BENIGN_PER_ROUND)
    assert fired == [5]  # 途中で 1 回だけ、即座に判定する
    assert score.detection == 1.0 and score.score == -100.0 < do_nothing.score
    assert score.attacker_score == 100.0


def test_penalty_stays_even_if_later_traffic_is_clean():
    score = play((10, 10), [True] * 5 + [False] * 35)
    assert score.overblocked and score.score == -100.0 and score.overblock_at == 5


def test_twenty_percent_is_the_boundary():
    assert play((1, 1), [False] * 20 + [True] * 5).overblocked       # 5 / 25 = 20%
    assert not play((1, 1), [False] * 21 + [True] * 5).overblocked   # 5 / 26 < 20%
    assert not play((1, 1), [True] * 4).overblocked                  # 件数が足りない


def test_summary_uses_totals_across_rounds():
    s = summarize([play((10, 10), [False] * 40), play((30, 0), spread(40, 2))])
    assert (s["detection"], s["false_positive"], s["defender_score"]) == (0.25, 0.025, 42.5)
    assert summarize([])["defender_score"] == 0.0


def test_benign_mix_size_is_fixed():
    assert len(build_benign(1, 1, 4.0)) == BENIGN_PER_ROUND
