"""Claude Code の代わりに、決まった答えを返す窓口。受付（鍵の確認など）は本物を使う。"""

from arena.launcher.claude_bridge import create_app
from arena.shared.auth import CLAUDE_KEY, load_key
from arena.shared.service import run_services
from tests.e2e.answers import ANSWERS


class StubCli:
    def problem(self) -> str:
        return ""

    def ask(self, system: str, user: str, schema: dict) -> dict:
        return ANSWERS["attack_plan" if "actions" in schema["properties"] else "waf_rule_changes"]

    def stop(self) -> None:
        pass


if __name__ == "__main__":
    run_services("claude_bridge", {"claude_bridge": create_app(load_key(CLAUDE_KEY), StubCli())})
