"""起動スクリプトのうち、アリーナを立ち上げなくても確かめられる部分。"""

import os
import shutil
import subprocess
import sys

from arena.launcher.native import ROOT
from arena.shared.auth import KEY_NAMES


def test_init_makes_keys_without_any_installed_package(tmp_path):
    shutil.copytree(ROOT / "arena", tmp_path / "arena", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ROOT / "scripts", tmp_path / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(ROOT / ".env.example", tmp_path)

    def init(*options: str) -> dict[str, str]:
        # -S を付けると、インストールしたパッケージが見えなくなる
        command = [sys.executable, "-S", str(tmp_path / "scripts/arena.py"), "init", *options]
        subprocess.run(command, check=True, capture_output=True, cwd=tmp_path)
        lines = (tmp_path / ".env").read_text(encoding="utf-8").splitlines()
        return dict(line.split("=", 1) for line in lines if line and not line.startswith("#"))

    first = init()
    keys = [first[name] for name in KEY_NAMES]
    assert all(len(key) >= 32 for key in keys) and len(set(keys)) == len(KEY_NAMES)
    assert first["LLM_PROVIDER"] == "lmstudio" and first["LLM_MODEL"] == ""
    assert first["ARENA_UID"] == (str(os.getuid()) if hasattr(os, "getuid") and os.getuid() else "")
    assert init() == first  # 使っている鍵を、うっかり作り直さない
    assert not set(keys) & set(init("--force").values())
