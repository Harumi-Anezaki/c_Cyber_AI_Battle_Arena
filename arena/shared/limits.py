"""試合全体の上限値。画面・設定・LLM の出力が、この値を超えることはない。"""

# ラウンド
DEFAULT_ROUNDS = 10
ABSOLUTE_MAX_ROUNDS = 30
MATCH_TIMEOUT_SEC = 1800

# 通信
ATTACKS_PER_ROUND_MAX = 60
ACTIONS_PER_ROUND_MAX = 3
BENIGN_PER_ROUND = 40
SEND_CONCURRENCY = 8
MAX_BODY_BYTES = 8192

# WAF ルール
MAX_RULES = 30
MAX_CHANGES_PER_ROUND = 8
MAX_PATTERN_CHARS = 200
MAX_INSPECT_CHARS = 2048

# LLM
LLM_TIMEOUT_SEC = 120
LLM_MAX_OUTPUT_TOKENS = 1600
LLM_MAX_PROMPT_CHARS = 24_000
LLM_MAX_SYSTEM_CHARS = 6_000


def clamp_rounds(value: int) -> int:
    """ラウンド数を検査する。上限を超える指定は、黙って丸めずに例外にする。"""
    if not 1 <= value <= ABSOLUTE_MAX_ROUNDS:
        raise ValueError(f"ラウンド数は 1〜{ABSOLUTE_MAX_ROUNDS} で指定してください（指定値: {value}）")
    return value
