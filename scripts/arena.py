"""サイバー攻防アリーナの起動スクリプト。

  python scripts/arena.py up --native     画面つきで起動（Docker なし版）
  python scripts/arena.py run --native    画面なしで 1 試合を行い、reports/ に結果を書き出す
  python scripts/arena.py init            Docker 版で使う鍵を .env に作る
"""

import argparse
import asyncio
import re
import sys
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# init は、パッケージを入れていない環境でも動かす。ほかの部品は up と run の中で読み込む
from arena.launcher import claude_cli, dotenv  # noqa: E402
from arena.shared.limits import ABSOLUTE_MAX_ROUNDS, DEFAULT_ROUNDS  # noqa: E402
from arena.shared.topology import LLM_PORTS, LOOPBACK, PORTS  # noqa: E402

URL = f"http://{LOOPBACK}:{PORTS['ui']}"


def model_name(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9][\w.\[\]-]*", value):
        raise argparse.ArgumentTypeError(f"モデル名に使えない文字があります: {value}")
    return value


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="サイバー攻防アリーナ")
    commands = parser.add_subparsers(dest="command", required=True)

    init = commands.add_parser("init", help="Docker 版で使う鍵を .env に作る")
    init.add_argument("--force", action="store_true", help="すでにある .env の鍵を作り直す")

    llm = argparse.ArgumentParser(add_help=False)
    llm.add_argument("--native", action="store_true", required=True, help="Docker を使わずに動かす")
    llm.add_argument("--provider", choices=list(LLM_PORTS), default="", help="LLM の接続先（既定: lmstudio）")
    llm.add_argument("--model", default="", help="モデル名（既定: google/gemma-4-e4b）")
    llm.add_argument("--claude-model", type=model_name, default=claude_cli.DEFAULT_MODEL,
                     help=f"Claude Code で戦わせる時のモデル（haiku、sonnet、opus など。既定: {claude_cli.DEFAULT_MODEL}）")

    up = commands.add_parser("up", parents=[llm], help="画面つきで起動する")
    up.add_argument("--open", action="store_true", help="ブラウザも開く")

    run = commands.add_parser("run", parents=[llm], help="画面なしで 1 試合を行う")
    run.add_argument("--rounds", type=int, default=DEFAULT_ROUNDS, help=f"ラウンド数（1〜{ABSOLUTE_MAX_ROUNDS}、既定 {DEFAULT_ROUNDS}）")
    run.add_argument("--seed", type=int, help="乱数シード（省略すると毎回変わる）")
    run.add_argument("--llm", choices=["auto", "claude", "off"], default="auto",
                     help="claude にすると Claude Code で、off にすると代替ロジックだけで動かす")
    run.add_argument("--duration", type=float, default=4.0, help="1 ラウンドの通信を流す秒数")
    return parser.parse_args()


def up(args: argparse.Namespace) -> int:
    from arena.launcher.native import NativeArena

    with NativeArena(args.provider, args.model, args.claude_model) as arena:
        print(f"起動しました: {URL}\n終了するには Ctrl+C を押してください", flush=True)
        if args.open:
            webbrowser.open(URL)
        try:
            while True:
                for role, process in arena.processes.items():
                    if process.poll() is not None:
                        print(f"{role} が終了したため、全体を止めます", file=sys.stderr)
                        return 1
                time.sleep(0.5)
        except KeyboardInterrupt:
            print("終了します")
            return 0


def run(args: argparse.Namespace) -> int:
    from arena.launcher.headless import play
    from arena.launcher.native import NativeArena

    settings = {"rounds": args.rounds, "seed": args.seed, "duration": args.duration,
                "use_llm": args.llm != "off", "engine": "claude" if args.llm == "claude" else "local"}
    with NativeArena(args.provider, args.model, args.claude_model):
        result = asyncio.run(play(settings))
    s = result["summary"]
    print(f"\n結果: 防衛側 {s['defender_score']} 点 / 攻撃側 {s['attacker_score']} 点  "
          f"検知率 {s['detection']:.1%}  誤検知率 {s['false_positive']:.1%}")
    print(f"レポート: reports/{result['report_id']}/")
    if result["error"]:
        print(result["error"], file=sys.stderr)
    return 0 if result["status"] == "finished" else 1


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")  # LLM の文に、端末の文字コードに無い文字があっても止まらない
    args = parse_args()
    try:
        if args.command == "init":
            return dotenv.create(ROOT, args.force)
        return up(args) if args.command == "up" else run(args)
    except RuntimeError as exc:
        print(exc, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
