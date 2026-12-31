"""通信の記録の型。"""

from typing import Literal

from pydantic import BaseModel, ConfigDict

Sender = Literal["attack", "benign"]


class LogEntry(BaseModel):
    """防衛側に渡す記録。攻撃か正常かの正解ラベルは入っていない。"""

    model_config = ConfigDict(extra="forbid")
    id: str
    at: float                # ラウンド開始からの秒数
    client_ip: str
    method: str
    path: str
    query: str               # 1 回デコードした値（アプリが受け取る形）
    body: str
    user_agent: str
    admin_token: str         # 先頭だけ残した伏せ字。無ければ空
    has_session: bool
    status: int
    blocked_by: str | None   # 遮断したルールの番号
    signals: list[str]       # 標的が記録した、気になる点


class TrafficRecord(LogEntry):
    """WAF が作る正式な記録。sender（正解ラベル）を含むため、審判だけが受け取る。"""

    seq: int
    round: int
    sender: Sender

    def to_log_entry(self) -> LogEntry:
        return LogEntry(**self.model_dump(include=set(LogEntry.model_fields)))
