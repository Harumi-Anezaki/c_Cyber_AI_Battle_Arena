"""README のデモ GIF を録画する時の操作手順（AI エージェントの録画スキルが読む）

LLM は使わず、代替ロジックで戦わせる。接続先を ollama にし、画面に出る、考える AI の状態は見本の応答にする。
録画すると reports/（Git の対象外）に試合結果が 1 件増える。
"""
import json
import os

SERVER = [".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python",
          "scripts/arena.py", "up", "--native", "--provider", "ollama"]
URL = "http://127.0.0.1:8700/"
READY_TIMEOUT = 100
SIZE = (1104, 621)
END_HOLD = 1.2
MAX_MB = 5
BROWSER = {"channel": "chromium", "args": ["--enable-unsafe-webgpu"]}
ALT = {
    "README.md": "Demo: the attacker and defender AI fight on the 3D arena until the result appears",
    "README.ja.md": "攻撃AIと防衛AIが 3D の戦場で戦い、結果発表になるまでのデモ",
    "README.zh-CN.md": "攻击 AI 与防御 AI 在 3D 战场对战直到公布结果的演示",
}


def before_load(demo):
    not_ready = {"ready": False, "detail": "", "label": "LM Studio", "model": "", "provider": "lmstudio"}
    status = {"running": False, "engines": {"local": not_ready, "claude": not_ready},
              "limits": {"default_rounds": 10, "max_rounds": 30, "attacks_per_round": 60, "benign_per_round": 40,
                         "llm_timeout": 120}}
    demo.page.route("**/api/status", lambda route: route.fulfill(json=status))

    # 短いデモにするため、通信を流す秒数と、見る人のための間を縮める
    def faster(route):
        body = json.loads(route.request.post_data)
        route.continue_(post_data=json.dumps({**body, "duration": 3, "pause": 0.6}))

    demo.page.route("**/api/match", faster)


def prepare(demo):
    # GIF の容量を抑えるため画面の揺れを止め、防衛側がルールを作った後の第2ラウンドから録画する
    demo.page.emulate_media(reduced_motion="reduce")
    demo.page.check(".engine input[value=off]")
    demo.page.fill(".start-row input[type=number] >> nth=0", "2")
    demo.page.fill(".start-row input[type=number] >> nth=1", "42")
    demo.page.click("button.go")
    demo.page.wait_for_selector(".cut-round:has-text('2/2')", state="attached", timeout=60000)


def run(demo):
    demo.page.wait_for_selector(".result", timeout=60000)
    demo.wait(1.0)
