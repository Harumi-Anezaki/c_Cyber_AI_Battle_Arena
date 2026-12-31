"""通信の宛先の正本。ここに無い相手へは、どのプロセスも接続できない。

宛先は定数で、環境変数・画面・LLM からは変えられない。選べるのは実行方式（ARENA_MODE）だけ。
"""

import os
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType


class Mode(StrEnum):
    NATIVE = "native"  # Docker なし。127.0.0.1 上の別プロセス
    DOCKER = "docker"  # Docker の内部ネットワーク


@dataclass(frozen=True)
class Endpoint:
    host: str
    port: int

    @property
    def origin(self) -> str:
        return f"http://{self.host}:{self.port}"


LOOPBACK = "127.0.0.1"
DOCKER_HOST = "host.docker.internal"

PORTS = MappingProxyType({
    "ui": 8700,
    "waf": 8701,
    "waf_admin": 8702,
    "target": 8703,
    "referee": 8704,
    "attacker": 8705,
    "defender": 8706,
    "llm_gateway": 8707,
    "claude_bridge": 8708,  # Docker なし版だけ
})

LLM_PORTS = MappingProxyType({"lmstudio": 1234, "ollama": 11434})

_DOCKER_NAMES = MappingProxyType({
    "ui": "ui",
    "waf": "waf",
    "waf_admin": "waf",
    "target": "target",
    "referee": "referee",
    "attacker": "attacker",
    "defender": "defender",
    "llm_gateway": "llm-gateway",
    "lmstudio": DOCKER_HOST,
    "ollama": DOCKER_HOST,
})

# 役割ごとに、接続を始めてよい相手。書かれていない組み合わせは例外になる。
OUTBOUND = MappingProxyType({
    "target": (),
    "waf": ("target",),
    "attacker": ("waf", "llm_gateway"),
    "defender": ("llm_gateway",),
    "referee": ("waf", "waf_admin", "attacker", "defender", "llm_gateway"),
    "llm_gateway": ("lmstudio", "ollama"),
    "ui_proxy": ("referee",),
    "claude_bridge": (),  # 外と通信するのは、ここから起動した Claude Code だけ
    "launcher": tuple(PORTS),  # 起動の確認と、画面なしの試合
})


# Docker なし版だけで許す接続。コンテナの中からは、PC の Claude Code に届かせない
NATIVE_OUTBOUND = MappingProxyType({"llm_gateway": ("claude_bridge",)})


def outbound(role: str, mode: Mode) -> tuple[str, ...]:
    return OUTBOUND.get(role, ()) + (NATIVE_OUTBOUND.get(role, ()) if mode is Mode.NATIVE else ())


def current_mode() -> Mode:
    value = os.environ.get("ARENA_MODE", Mode.NATIVE)
    try:
        return Mode(value)
    except ValueError:
        raise RuntimeError(f"ARENA_MODE は native か docker です（指定値: {value}）") from None


def endpoint(name: str, mode: Mode) -> Endpoint:
    port = LLM_PORTS[name] if name in LLM_PORTS else PORTS[name]
    return Endpoint(LOOPBACK if mode is Mode.NATIVE else _DOCKER_NAMES[name], port)


def allowed_endpoints(role: str, mode: Mode) -> frozenset[Endpoint]:
    return frozenset(endpoint(name, mode) for name in outbound(role, mode))
