"""送信先の固定。許可外の宛先は、必ず例外になる。"""

import asyncio

import httpx
import pytest

from arena.shared.errors import ForbiddenTargetError
from arena.shared.locked_client import LockedClient, LockedTransport, assert_destination
from arena.shared.topology import OUTBOUND, Endpoint, Mode, endpoint

WAF = Endpoint("127.0.0.1", 8701)
REFUSED = [
    "https://127.0.0.1:8701/", "http://127.0.0.1/", "http://127.0.0.1:50021/", "http://localhost:8701/",
    "http://example.com:8701/", "http://127.0.0.1@example.com:8701/", "http://127.0.0.1:8701@example.com/",
    "http://127.0.0.1.example.com:8701/", "http://waf.example.com:8701/", "http://2130706433:8701/",
    "http://0x7f.1:8701/", "http://127.1:8701/", "http://[::1]:8701/", "http://[::ffff:127.0.0.1]:8701/",
    "http://0.0.0.0:8701/", "http://127.0.0.1:8701\\@example.com/", "http://192.168.0.1:8701/", "//example.com/x",
    "http://127.0.0.1:99999/", "http://user@127.0.0.1:8701/", "file:///etc/passwd", "",
]


def send(client: LockedClient, target: str, **kwargs):
    async def main():
        async with client:
            return await client.request("GET", target, **kwargs)
    return asyncio.run(main())


@pytest.mark.parametrize("url", REFUSED)
def test_lookalike_addresses_are_refused(url):
    with pytest.raises(ForbiddenTargetError):
        assert_destination(url, WAF)


def test_only_the_two_fixed_addresses_exist_for_the_attack_target():
    assert endpoint("waf", Mode.NATIVE).origin == "http://127.0.0.1:8701"
    assert endpoint("waf", Mode.DOCKER).origin == "http://waf:8701"
    assert_destination("http://127.0.0.1:8701/api/search?q=1", WAF)


@pytest.mark.parametrize("target", ["http://example.com/", "//example.com/", "example.com", "/\\example.com", "", "/検索"])
def test_callers_can_only_pass_an_encoded_path(target):
    with pytest.raises(ForbiddenTargetError):
        send(LockedClient("attacker", "waf", transport=httpx.MockTransport(lambda r: httpx.Response(200))), target)


def test_transport_checks_again_right_before_sending():
    """クライアントを経由せずに別の宛先を渡しても、送信の直前で止まる。"""
    async def main():
        async with httpx.AsyncClient(transport=LockedTransport(WAF, httpx.MockTransport(lambda r: httpx.Response(200)))) as c:
            assert (await c.get("http://127.0.0.1:8701/ok")).status_code == 200
            with pytest.raises(ForbiddenTargetError):
                await c.get("http://example.com:8701/")
            with pytest.raises(ForbiddenTargetError):
                await c.get("http://127.0.0.1:8701/", headers={"Host": "example.com"})
    asyncio.run(main())


def test_redirects_are_not_followed():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(302, headers={"Location": "http://example.com/"})

    response = send(LockedClient("attacker", "waf", transport=httpx.MockTransport(handler)), "/api/search")
    assert response.status_code == 302 and calls == ["http://127.0.0.1:8701/api/search"]


def test_proxy_settings_and_target_overrides_in_the_environment_are_ignored(monkeypatch):
    for name in ("HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy", "HTTPS_PROXY"):
        monkeypatch.setenv(name, "http://example.com:3128")
    monkeypatch.setenv("TARGET_URL", "http://example.com")
    client = LockedClient("attacker", "waf")
    assert not client._client._mounts and client._endpoint == WAF
    asyncio.run(client.aclose())


@pytest.mark.parametrize(("role", "destination"), [
    ("attacker", "target"), ("attacker", "waf_admin"), ("attacker", "referee"), ("attacker", "defender"),
    ("attacker", "lmstudio"), ("defender", "waf"), ("defender", "waf_admin"), ("defender", "target"),
    ("defender", "referee"), ("target", "waf"), ("referee", "target"), ("ui_proxy", "waf"), ("unknown", "waf"),
])
def test_each_role_can_only_reach_its_own_partners(role, destination):
    with pytest.raises(ForbiddenTargetError):
        LockedClient(role, destination)


def test_the_defender_can_only_talk_to_the_llm_gateway():
    assert OUTBOUND["defender"] == ("llm_gateway",) and OUTBOUND["target"] == ()
