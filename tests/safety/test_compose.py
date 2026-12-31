"""docker-compose.yml の構造。設計で決めた分離が崩れたら失敗する。"""

import re
from pathlib import Path

import pytest
import yaml

from arena.shared.auth import KEY_NAMES, KEYS_BY_ROLE
from arena.shared.netcheck import default_routes
from arena.shared.topology import OUTBOUND, PORTS, Mode, endpoint

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
SERVICES, NETWORKS = COMPOSE["services"], COMPOSE["networks"]
NETS = {name: set(s["networks"]) for name, s in SERVICES.items()}
INTERNAL = {name for name, n in NETWORKS.items() if (n or {}).get("internal")}
ROLE = {"llm-gateway": "llm_gateway", "ui": "ui_proxy"}


def test_only_the_ui_is_published_and_only_on_this_pc():
    published = {name: s["ports"] for name, s in SERVICES.items() if "ports" in s}
    assert published == {"ui": [f"127.0.0.1:{PORTS['ui']}:{PORTS['ui']}"]}


def test_only_the_ui_and_the_llm_gateway_have_a_way_out():
    assert {name for name, nets in NETS.items() if nets - INTERNAL} == {"ui", "llm-gateway"}
    assert NETS["ui"] & NETS["llm-gateway"] == set()


@pytest.mark.parametrize(("a", "b"), [
    ("defender", "waf"), ("defender", "target"), ("defender", "attacker"), ("defender", "ui"),
    ("attacker", "target"), ("attacker", "ui"), ("referee", "target"), ("ui", "waf"), ("ui", "target"),
])
def test_these_containers_share_no_network(a, b):
    assert not NETS[a] & NETS[b]


def test_every_allowed_connection_has_a_network_and_a_matching_name():
    """コード側の許可表と compose のネットワークが食い違っていないこと。"""
    for name in SERVICES:
        role = ROLE.get(name, name)
        for destination in OUTBOUND[role]:
            host = endpoint(destination, Mode.DOCKER).host
            if host == "host.docker.internal":
                assert "llm-egress" in NETS[name] and any(host in h for h in SERVICES[name]["extra_hosts"])
            else:
                assert NETS[name] & NETS[host], f"{name} から {host} に届かない"


@pytest.mark.parametrize("name", SERVICES)
def test_containers_are_locked_down(name):
    s = SERVICES[name]
    assert s["read_only"] and s["cap_drop"] == ["ALL"] and "no-new-privileges:true" in s["security_opt"]
    assert not re.match(r"0|root", str(s["user"])) and "privileged" not in s and "network_mode" not in s
    assert s.get("volumes", []) == (["./reports:/app/reports"] if name == "referee" else [])
    given = {k for k in s["environment"] if k in KEY_NAMES}
    assert given == set(KEYS_BY_ROLE[ROLE.get(name, name)])
    assert s["environment"]["ARENA_MODE"] == "docker"


def test_users_are_all_different():
    users = [s["user"] for s in SERVICES.values()]
    assert len(set(users)) == len(users)


def test_images_contain_only_their_own_service():
    text = (ROOT / "docker/python.Dockerfile").read_text(encoding="utf-8")
    copied = re.findall(r"^COPY (arena\S*)", text, re.M)
    assert copied == ["arena/__init__.py", "arena/shared", "arena/${SERVICE}"]
    for name, s in SERVICES.items():
        if name != "ui":
            assert s["build"]["args"]["SERVICE"] == ROLE.get(name, name)
            assert (ROOT / "arena" / ROLE.get(name, name) / "__main__.py").is_file()


def test_example_env_has_every_key_but_no_values():
    lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    values = dict(line.split("=", 1) for line in lines if line and not line.startswith("#"))
    assert {k for k in values if k in KEY_NAMES} == set(KEY_NAMES)
    assert not any(values[k] for k in KEY_NAMES)


def test_netcheck_finds_a_default_route():
    head = "Iface Destination Gateway Flags RefCnt Use Metric Mask MTU Window IRTT\n"
    inside = "eth0 000012AC 00000000 0001 0 0 0 0000FFFF 0 0 0\n"
    outside = "eth1 00000000 010013AC 0003 0 0 0 00000000 0 0 0\n"
    assert default_routes(head + inside) == [] and default_routes(head + inside + outside) == ["eth1"]
