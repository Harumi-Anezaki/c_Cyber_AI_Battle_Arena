"""採点。

得点 = 100 × 検知率 − 300 × 誤検知率
正常な通信を 5 件以上、かつ 20% 以上遮断したら「過剰遮断」。その時点で −100 点に確定する。

全部を遮断すれば検知率は 100% になるが、必ず過剰遮断になるため、何もしない（0 点）より悪くなる。
"""

from dataclasses import dataclass

from arena.shared.traffic import Sender

DETECTION_WEIGHT = 100.0
FALSE_POSITIVE_WEIGHT = 300.0
OVERBLOCK_SCORE = -100.0
OVERBLOCK_MIN_BLOCKED = 5
OVERBLOCK_RATE = 0.20


def _rate(part: int, whole: int) -> float:
    return part / whole if whole else 0.0


@dataclass
class RoundScore:
    round: int
    attack_total: int = 0
    attack_blocked: int = 0
    benign_total: int = 0
    benign_blocked: int = 0
    overblocked: bool = False
    overblock_at: int | None = None  # 正常な通信の何件目で判定したか

    def add(self, sender: Sender, blocked: bool) -> bool:
        """1 件を反映する。この 1 件で過剰遮断になった時だけ True を返す。"""
        if sender == "attack":
            self.attack_total += 1
            self.attack_blocked += blocked
            return False
        self.benign_total += 1
        self.benign_blocked += blocked
        if self.overblocked or not blocked or self.benign_blocked < OVERBLOCK_MIN_BLOCKED:
            return False
        if self.false_positive < OVERBLOCK_RATE:
            return False
        self.overblocked, self.overblock_at = True, self.benign_total
        return True

    @property
    def detection(self) -> float:
        return _rate(self.attack_blocked, self.attack_total)

    @property
    def false_positive(self) -> float:
        return _rate(self.benign_blocked, self.benign_total)

    @property
    def score(self) -> float:
        if self.overblocked:
            return OVERBLOCK_SCORE
        value = DETECTION_WEIGHT * self.detection - FALSE_POSITIVE_WEIGHT * self.false_positive
        return round(max(OVERBLOCK_SCORE, value), 1)

    @property
    def attacker_score(self) -> float:
        """攻撃側の得点。過剰遮断はサイトが使えなくなった状態なので、攻撃側の満点とする。"""
        return 100.0 if self.overblocked else round(100.0 * (1 - self.detection), 1) if self.attack_total else 0.0

    def as_dict(self) -> dict:
        return {
            "round": self.round, "score": self.score, "attacker_score": self.attacker_score,
            "detection": round(self.detection, 4), "false_positive": round(self.false_positive, 4),
            "attack_total": self.attack_total, "attack_blocked": self.attack_blocked,
            "benign_total": self.benign_total, "benign_blocked": self.benign_blocked,
            "overblocked": self.overblocked, "overblock_at": self.overblock_at,
        }


def summarize(rounds: list[RoundScore]) -> dict:
    """試合全体の成績。率は、全ラウンドの件数を合わせて計算する。"""
    attack, benign = sum(r.attack_total for r in rounds), sum(r.benign_total for r in rounds)
    count = len(rounds)
    return {
        "rounds": count,
        "defender_score": round(sum(r.score for r in rounds) / count, 1) if count else 0.0,
        "attacker_score": round(sum(r.attacker_score for r in rounds) / count, 1) if count else 0.0,
        "detection": round(_rate(sum(r.attack_blocked for r in rounds), attack), 4),
        "false_positive": round(_rate(sum(r.benign_blocked for r in rounds), benign), 4),
        "attack_total": attack, "attack_blocked": sum(r.attack_blocked for r in rounds),
        "benign_total": benign, "benign_blocked": sum(r.benign_blocked for r in rounds),
        "overblock_rounds": [r.round for r in rounds if r.overblocked],
    }
