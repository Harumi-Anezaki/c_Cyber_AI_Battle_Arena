"""E2E テストで共通に使う、試合の進め方。"""

import asyncio
import json
import shutil
from contextlib import contextmanager

from arena.launcher.headless import play
from arena.launcher.native import ROOT

FAST = {"seed": 7, "use_llm": False, "duration": 0.5}


@contextmanager
def played(**settings):
    """1 試合を行い、レポートを渡す。テストで作ったレポートは最後に消す。"""
    folder = ROOT / "reports" / asyncio.run(play({**FAST, **settings}))["report_id"]
    try:
        yield json.loads((folder / "report.json").read_text(encoding="utf-8")), folder
    finally:
        shutil.rmtree(folder)
