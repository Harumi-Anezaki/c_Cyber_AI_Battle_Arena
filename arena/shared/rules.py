"""WAF ルールの型。防衛側が出せるのは、この 4 種類のデータだけ。"""

import ipaddress
from typing import Annotated, Literal

import re2
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from arena.shared.limits import MAX_CHANGES_PER_ROUND, MAX_PATTERN_CHARS, MAX_RULES

PathPrefix = Annotated[str, Field(pattern=r"^/[A-Za-z0-9/_-]*$", max_length=60)]
Source = Literal["llm", "fallback"]

_OPTIONS = re2.Options()
_OPTIONS.log_errors = False
_OPTIONS.max_mem = 1 << 20


def compile_pattern(pattern: str):
    """RE2 で組み立てる。RE2 は入力の長さに比例した時間で終わるため、式の作りで固まらない。"""
    if len(pattern) > MAX_PATTERN_CHARS:
        raise ValueError(f"正規表現は {MAX_PATTERN_CHARS} 文字までです")
    try:
        return re2.compile(pattern, _OPTIONS)
    except re2.error as exc:
        detail = exc.args[0] if exc.args else exc
        text = detail.decode(errors="replace") if isinstance(detail, bytes) else str(detail)
        raise ValueError(f"RE2 で使えない正規表現です: {text}") from None


class _Spec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(default="", max_length=300)


class RegexRule(_Spec):
    type: Literal["regex"]
    field: Literal["query", "body", "path", "user_agent"]
    pattern: str = Field(min_length=1, max_length=MAX_PATTERN_CHARS)
    transforms: list[Literal["url_decode", "html_unescape", "lowercase"]] = Field(default=[], max_length=3)
    path_prefix: PathPrefix = "/"

    @field_validator("pattern")
    @classmethod
    def _compiles(cls, value: str) -> str:
        compile_pattern(value)
        return value


class RateLimitRule(_Spec):
    type: Literal["rate_limit"]
    path_prefix: PathPrefix
    max_requests: int = Field(ge=1, le=200)
    window_sec: int = Field(ge=1, le=60)
    count: Literal["all", "failures"] = "all"


class IpBlockRule(_Spec):
    type: Literal["ip_block"]
    cidr: str = Field(max_length=18)

    @field_validator("cidr")
    @classmethod
    def _is_network(cls, value: str) -> str:
        return str(ipaddress.IPv4Network(value, strict=False))


class HeaderRule(_Spec):
    type: Literal["header_check"]
    header: Literal["x-admin-token", "x-session", "user-agent"]
    condition: Literal["missing", "match", "not_match"]
    pattern: str = Field(default="", max_length=MAX_PATTERN_CHARS)
    path_prefix: PathPrefix = "/"

    @model_validator(mode="after")
    def _pattern_when_needed(self) -> "HeaderRule":
        if self.condition != "missing":
            if not self.pattern:
                raise ValueError("match / not_match には pattern が必要です")
            compile_pattern(self.pattern)
        return self


RuleSpec = Annotated[RegexRule | RateLimitRule | IpBlockRule | HeaderRule, Field(discriminator="type")]


class Rule(BaseModel):
    """審判が番号を付けて採用したルール。"""

    model_config = ConfigDict(extra="forbid")
    id: str
    source: Source
    added_round: int
    spec: RuleSpec


class RuleSet(BaseModel):
    version: int = 0
    rules: list[Rule] = Field(default=[], max_length=MAX_RULES)


class Proposal(BaseModel):
    """防衛側の回答。追加するルールは、審判が検査するまで生のデータとして扱う。"""

    model_config = ConfigDict(extra="forbid")
    analysis: str = Field(default="", max_length=600)
    add: list[dict] = Field(default=[], max_length=MAX_CHANGES_PER_ROUND)
    remove: list[str] = Field(default=[], max_length=MAX_RULES)
    source: Source
    note: str = Field(default="", max_length=300)


def describe(spec: RuleSpec) -> str:
    """画面とレポートに出す、1 行の説明。"""
    match spec:
        case RegexRule():
            how = f"（{' → '.join(spec.transforms)} の後）" if spec.transforms else ""
            where = "" if spec.path_prefix == "/" else f"{spec.path_prefix} の "
            return f"{where}{spec.field}{how} が /{spec.pattern}/ に一致したら遮断"
        case RateLimitRule():
            what = "失敗" if spec.count == "failures" else "通信"
            return f"{spec.path_prefix} への{what}が、1 IP あたり {spec.window_sec} 秒に {spec.max_requests} 回を超えたら遮断"
        case IpBlockRule():
            return f"{spec.cidr} からの通信を遮断"
        case HeaderRule():
            cond = {"missing": "が無ければ", "match": f"が /{spec.pattern}/ に一致したら",
                    "not_match": f"が /{spec.pattern}/ に一致しなければ"}[spec.condition]
            return f"{spec.path_prefix} で {spec.header} {cond}遮断"
