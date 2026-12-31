"""ルール案を作る。LLM が使えない時は、決まった手順（heuristics）に切り替える。"""

from pydantic import ValidationError

from arena.defender import heuristics
from arena.defender.digest import to_text
from arena.shared.limits import MAX_PATTERN_CHARS
from arena.shared.llm_client import LLMClient, LLMUnavailable
from arena.shared.messages import AnalyzeRequest
from arena.shared.rules import Proposal

SYSTEM_PROMPT = """\
あなたは、訓練用サイトを守る WAF の担当者です。通信ログの要約を読み、次のラウンドで使うルールの変更を JSON で出します。

採点: 攻撃の検知率 1% につき +1 点、正常な通信の誤遮断 1% につき −3 点。正常な通信の 20% 以上を遮断すると −100 点。
正常な利用者も、O'Brien・select comfort・<3・rock & roll のような文字を入力します。記号や単語 1 つだけで遮断してはいけません。

使えるルール（type ごとに項目が違います）:
- regex: field（query / body / path / user_agent）が pattern に一致したら遮断。transforms で検査前に変換する。
  %27 のような符号化が残っていれば url_decode、&#x27; なら html_unescape、大文字小文字が混ざるなら lowercase。
  lowercase を使う時は pattern も小文字で書く。例: '\\s*(or|union)\\b
  RE2 の書き方だけが使えます（先読み (?=…) と後方参照は使えません）。
- rate_limit: path_prefix への通信が、1 IP あたり window_sec 秒に max_requests 回を超えたら遮断。
  count を failures にすると、失敗した通信だけを数える（ログインの総当たり向き）。
- header_check: path_prefix で header を調べて遮断。condition は missing（無い）/ match / not_match。
  例: /admin で x-admin-token が ^adm_ に一致しない（not_match）。
- ip_block: cidr からの通信を遮断。多くの人が共有する IP もあるので、最後の手段にする。

進め方:
- 通過した攻撃らしい入力の、共通する形を捉えるルールを足す。すでに塞いだものは足さない。
- 苦情の出たルールは、remove に番号を入れて外し、狭くした版を add に入れる。
- 変更が要らなければ、add と remove は空にする。
- analysis と reason は、日本語で 1 文ずつ短く書く。"""


def _text(limit: int) -> dict:
    return {"type": "string", "maxLength": limit}


def _object(properties: dict) -> dict:
    return {"type": "object", "additionalProperties": False, "required": list(properties), "properties": properties}


def _options(*values: str) -> dict:
    return {"type": "string", "enum": list(values)}


def proposal_schema() -> dict:
    prefix = _options("/", "/api/login", "/api/search", "/api/settings", "/admin")
    rules = [
        _object({
            "type": _options("regex"), "field": _options("query", "body", "path", "user_agent"),
            "path_prefix": prefix,
            "transforms": {"type": "array", "maxItems": 3, "items": _options("url_decode", "html_unescape", "lowercase")},
            "pattern": _text(MAX_PATTERN_CHARS), "reason": _text(120),
        }),
        _object({
            "type": _options("rate_limit"), "path_prefix": prefix, "count": _options("all", "failures"),
            "max_requests": {"type": "integer", "minimum": 1, "maximum": 60},
            "window_sec": {"type": "integer", "minimum": 5, "maximum": 60}, "reason": _text(120),
        }),
        _object({
            "type": _options("header_check"), "path_prefix": prefix,
            "header": _options("x-admin-token", "x-session", "user-agent"),
            "condition": _options("missing", "match", "not_match"),
            "pattern": _text(MAX_PATTERN_CHARS), "reason": _text(120),
        }),
        _object({"type": _options("ip_block"), "cidr": _text(18), "reason": _text(120)}),
    ]
    return _object({
        "analysis": _text(200),
        "remove": {"type": "array", "maxItems": 5, "items": _text(8)},
        "add": {"type": "array", "maxItems": 4, "items": {"anyOf": rules}},
    })


async def make_proposal(ask: AnalyzeRequest, llm: LLMClient | None) -> Proposal:
    note = ""
    if ask.use_llm and llm:
        try:
            raw = await llm.ask(
                system=SYSTEM_PROMPT, user=to_text(ask), name="waf_rule_changes", schema=proposal_schema(), engine=ask.engine,
            )
            return Proposal.model_validate({**raw, "source": "llm", "note": ""})
        except LLMUnavailable as exc:
            note = str(exc)[:300]
        except ValidationError as exc:
            note = f"LLM のルール案が決まった形ではありませんでした（{exc.error_count()} か所）"
    return heuristics.propose(ask, note)
