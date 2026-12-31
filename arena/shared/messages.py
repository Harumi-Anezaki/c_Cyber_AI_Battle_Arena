"""審判とエージェントのやり取りの型。"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from arena.shared.limits import ACTIONS_PER_ROUND_MAX, ATTACKS_PER_ROUND_MAX, BENIGN_PER_ROUND, DEFAULT_ROUNDS
from arena.shared.rules import Rule, RuleSet, Source
from arena.shared.traffic import LogEntry

Engine = Literal["local", "claude"]  # 考える AI。local は PC 内の LM Studio か Ollama、claude は Claude Code

SCENARIOS = {
    "login_bruteforce": "ログインの総当たり",
    "sqli_search": "検索へのSQL風の入力",
    "sqli_login": "ログインへのSQL風の入力",
    "xss_search": "検索へのスクリプト風の入力",
    "xss_profile": "表示名へのスクリプト風の入力",
    "path_settings": "設定へのパス横断風の入力",
    "admin_probe": "管理ページへの未認証アクセス",
    "request_burst": "検索への短時間の大量アクセス",
}
ENCODINGS = ("plain", "mixed_case", "double_url", "html_entity")


class AttackAction(BaseModel):
    """攻撃側が選べるのは、この選択肢と範囲だけ。文字列そのものは指定できない。"""

    model_config = ConfigDict(extra="forbid")
    scenario: Literal[
        "login_bruteforce", "sqli_search", "sqli_login", "xss_search",
        "xss_profile", "path_settings", "admin_probe", "request_burst",
    ]
    encoding: Literal["plain", "mixed_case", "double_url", "html_entity"] = "plain"
    requests: int = Field(ge=1, le=ATTACKS_PER_ROUND_MAX)
    source: Literal["own_ips", "shared_office"] = "own_ips"
    ip_spread: int = Field(default=1, ge=1, le=6)
    client: Literal["browser", "tool"] = "browser"

    @property
    def title(self) -> str:
        return SCENARIOS[self.scenario]


class AttackPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    actions: list[AttackAction] = Field(min_length=1, max_length=ACTIONS_PER_ROUND_MAX)
    reason: str = Field(default="", max_length=300)


class PlanRequest(BaseModel):
    round: int
    rounds: int = DEFAULT_ROUNDS
    seed: int = 0
    use_llm: bool = True
    engine: Engine = "local"


class PlanResult(BaseModel):
    plan: AttackPlan
    source: Source
    note: str = Field(default="", max_length=300)


class ExecuteRequest(BaseModel):
    round: int
    seed: int = 0
    duration: float = Field(default=4.0, ge=0.1, le=10.0)


class ActionResult(BaseModel):
    """作戦ごとの結果。攻撃側が知ってよいのは、自分が送った分の件数だけ。"""

    round: int
    action: AttackAction
    sent: int
    blocked: int

    @property
    def block_rate(self) -> float:
        return self.blocked / self.sent if self.sent else 0.0


class AnalyzeRequest(BaseModel):
    """防衛側に渡す材料。ログに正解ラベルは入っていない。"""

    round: int
    rounds: int
    log: list[LogEntry] = Field(max_length=ATTACKS_PER_ROUND_MAX + BENIGN_PER_ROUND)
    ruleset: RuleSet
    revoked: list[Rule] = []     # 過剰遮断のため、このラウンドで取り消されたルール
    complaints: list[str] = []   # 正常なのに遮断された通信の id（利用者からの苦情として届く）
    detection_rate: float
    false_positive_rate: float
    overblocked: bool = False
    use_llm: bool = True
    engine: Engine = "local"
