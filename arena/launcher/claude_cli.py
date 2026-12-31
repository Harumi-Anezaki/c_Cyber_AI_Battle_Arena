"""Claude Code（CLI）を裏で呼ぶ。

渡すのは文章だけで、道具（コマンドの実行、ファイルの読み書き、Web への接続）は 1 つも持たせない。
利用者の設定・CLAUDE.md・フック・MCP は読み込ませず、会話の記録も残させない。
"""

import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from arena.shared.limits import LLM_TIMEOUT_SEC

DEFAULT_MODEL = "sonnet"
_EXE = "claude.exe" if sys.platform == "win32" else "claude"
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # Windows で、呼ぶたびに黒い画面が開くのを防ぐ

# 緩めると、攻撃の文章を読んだ AI が PC を操作できてしまう。tests/safety/test_claude.py で確かめている
_ISOLATION = (
    "--tools", "",                   # 道具を持たせない
    "--strict-mcp-config",           # MCP サーバーにつながせない
    "--safe-mode",                   # CLAUDE.md・フック・プラグイン・スキルを読み込ませない
    "--setting-sources", "",         # 利用者とフォルダの設定を読み込ませない
    "--disable-slash-commands",
    "--permission-mode", "dontAsk",  # 許可が要る操作は、聞かずに断る
    "--no-session-persistence",      # 会話の記録を残さない
)
# CLI に引き継ぐ環境変数。ANTHROPIC_API_KEY は渡さない（あると、ログイン中のプランではなく従量課金になる）
_INHERIT = (
    "PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL",
    "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "USER", "LOGNAME", "CLAUDE_CONFIG_DIR",
)
_SETTINGS = {
    "DISABLE_AUTOUPDATER": "1",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
    "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
    "CLAUDE_CODE_DISABLE_ATTACHMENTS": "1",  # 文章に「@ファイル名」があっても、中身を読ませない
    "CLAUDE_CODE_SKIP_PROMPT_HISTORY": "1",
    "CLAUDE_CODE_MAX_RETRIES": "2",          # 混んでいる時に粘らず、代替ロジックに切り替える
    "MAX_STRUCTURED_OUTPUT_RETRIES": "2",
}
_LOGIN_OK_SEC, _LOGIN_NG_SEC = 600, 15  # ログインの確認をやり直すまでの秒数
_NEED_LOGIN = "Claude Code にログインしていません。Claude Code で /login を実行してください"


class ClaudeError(RuntimeError):
    """Claude Code から、使える答えを得られなかった。"""


def _version(path: Path) -> list[int]:
    return [int(n) for n in re.findall(r"\d+", path.parts[-4])]  # …/anthropic.claude-code-2.1.358-win32-x64/resources/…


def find() -> Path | None:
    """PATH、公式の入れ場所、エディタの拡張機能（同じ CLI が入っている）の順に探す。"""
    home, on_path = Path.home(), shutil.which("claude")
    candidates = [Path(on_path)] if on_path else []
    if sys.platform == "win32" and on_path:
        # npm で入れると PATH にあるのは .cmd で、本体は別の場所にある。.cmd は引数の記号を命令と取り違えるので使わない
        candidates = [p for p in candidates if p.suffix.lower() == ".exe"]
        candidates.append(Path(on_path).parent / "node_modules/@anthropic-ai/claude-code/bin/claude.exe")
    candidates.append(home / ".local/bin" / _EXE)
    bundled = home.glob(f".*/extensions/anthropic.claude-code-*/resources/native-binary/{_EXE}")
    candidates += sorted(bundled, key=_version, reverse=True)
    return next((path.resolve() for path in candidates if path.is_file()), None)


def command(program: Path, model: str, system: str, schema: dict) -> list[str]:
    return [
        str(program), "--print", *_ISOLATION, "--model", model, "--effort", "low", "--max-turns", "4",
        "--output-format", "json", "--system-prompt", system, "--json-schema", json.dumps(schema),
    ]


def environment() -> dict[str, str]:
    return {name: os.environ[name] for name in _INHERIT if name in os.environ} | _SETTINGS


def read_answer(stdout: str, stderr: str) -> dict:
    try:
        result = json.loads(stdout)
    except ValueError:
        reason = (stderr or stdout).strip()[:150] or "出力がありません"
        hint = "。Claude Code を新しくしてください" if "unknown option" in reason else ""
        raise ClaudeError(f"Claude Code を動かせませんでした（{reason}）{hint}") from None
    text = str(result.get("result") or result.get("subtype") or "")[:200]
    if result.get("is_error"):
        raise ClaudeError(_NEED_LOGIN if "/login" in text else f"Claude Code がエラーを返しました: {text}")
    answer = result.get("structured_output")
    if not isinstance(answer, dict):
        raise ClaudeError(f"Claude Code が、決まった形で答えませんでした: {text}")
    return answer


def _talk(process: subprocess.Popen, text: str | None, limit: float) -> tuple[str, str]:
    """文章を渡し、終わるまで待つ。時間を過ぎたら、止めて片付けてから TimeoutExpired を出す。"""
    try:
        return process.communicate(text, timeout=limit)
    except subprocess.TimeoutExpired:
        process.kill()
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.communicate(timeout=5)
        raise


class ClaudeCli:
    def __init__(self, program: Path, model: str, workdir: Path):
        self.program, self.model, self.workdir = program, model, workdir
        self._lock = threading.Lock()
        self._running: subprocess.Popen | None = None
        self._login = (float("-inf"), "")  # 確かめた時刻と、使えない理由

    def _start(self, args: list[str]) -> subprocess.Popen:
        try:
            return subprocess.Popen(
                args, executable=str(self.program), cwd=self.workdir, env=environment(), creationflags=_NO_WINDOW,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", errors="replace",
            )
        except OSError as exc:
            raise ClaudeError(f"Claude Code を起動できません（{type(exc).__name__}）。アリーナを起動し直してください") from None

    def problem(self) -> str:
        """使えない理由。使えるなら空。CLI を起動して確かめるので、結果をしばらく覚えておく。"""
        checked, reason = self._login
        if time.monotonic() - checked < (_LOGIN_NG_SEC if reason else _LOGIN_OK_SEC):
            return reason
        try:
            process = self._start([str(self.program), "auth", "status"])
            _talk(process, None, 20)  # 出力にはメールアドレスなどが入るので、読まずに捨てる
            reason = {0: "", 1: _NEED_LOGIN}.get(process.returncode, "Claude Code のログインを確かめられません")
        except subprocess.TimeoutExpired:
            reason = "Claude Code の応答がありません"
        except ClaudeError as exc:
            reason = str(exc)
        self._login = (time.monotonic(), reason)
        return reason

    def ask(self, system: str, user: str, schema: dict) -> dict:
        with self._lock:
            self._kill()  # 試合は 1 つずつなので、まだ動いているのは、止めた試合の質問だけ
            process = self._running = self._start(command(self.program, self.model, system, schema))
        try:
            return read_answer(*_talk(process, user, LLM_TIMEOUT_SEC))
        except subprocess.TimeoutExpired:
            raise ClaudeError(f"Claude Code の回答が {LLM_TIMEOUT_SEC} 秒以内に終わりませんでした") from None

    def stop(self) -> None:
        with self._lock:
            self._kill()

    def _kill(self) -> None:
        if self._running and self._running.poll() is None:
            self._running.kill()
