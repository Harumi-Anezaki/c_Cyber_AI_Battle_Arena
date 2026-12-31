"""プロセス全体の監視。

Python の監査フックで、接続・名前解決・ファイル変更・プロセス起動を見張り、許可の無いものを例外で止める。
locked_client を通らない処理（ライブラリの内部など）も対象になる。一度有効にすると解除できない。
プロセスを起動できるのは、runnable に実行ファイルを 1 つ指定した時だけで、起動できるのもそのファイルだけ。

注意: Windows の ProactorEventLoop の接続は監査フックに届かない。
そのため service.py は、必ず SelectorEventLoop で動かす。
"""

import ipaddress
import os
import sys
from collections.abc import Callable
from pathlib import Path

from arena.shared.errors import ForbiddenOperationError, ForbiddenTargetError
from arena.shared.topology import LOOPBACK, Mode, allowed_endpoints

_SPAWN_EVENTS = frozenset({
    "subprocess.Popen", "os.system", "os.exec", "os.spawn", "os.posix_spawn",
    "os.startfile", "os.startfile/2", "os.fork", "os.forkpty", "pty.spawn", "_winapi.CreateProcess",
})
# 1 つ目の引数が、起動する実行ファイルのパスになっているもの
_SPAWN_WITH_PATH = frozenset({"subprocess.Popen", "os.posix_spawn", "_winapi.CreateProcess"})
# イベント名と、引数のうちパスが入っている個数
_FILE_CHANGE_EVENTS = {
    "os.remove": 1, "os.rmdir": 1, "os.mkdir": 1, "os.truncate": 1, "os.chmod": 1, "os.chown": 1,
    "os.rename": 2, "os.link": 2, "os.symlink": 2, "shutil.rmtree": 1, "shutil.move": 2,
}
_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
_NAME_EVENTS = frozenset({"socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr"})

_armed = False


def is_armed() -> bool:
    return _armed


def _is_write(mode: object, flags: object) -> bool:
    if isinstance(mode, str) and any(c in mode for c in "wax+"):
        return True
    return isinstance(flags, int) and bool(flags & _WRITE_FLAGS)


def _is_private(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return False


def _same_file(path: object, allowed: str) -> bool:
    return isinstance(path, str) and os.path.normcase(os.path.realpath(path)) == allowed


def build_hook(role: str, mode: Mode, writable: Path | None, runnable: Path | None = None) -> Callable[[str, tuple], None]:
    endpoints = allowed_endpoints(role, mode)
    literal = {(e.host, e.port) for e in endpoints}
    ports = {e.port for e in endpoints}
    names = {e.host for e in endpoints} | {LOOPBACK, "0.0.0.0", "", None}
    root = os.path.realpath(writable) if writable else None
    program = os.path.normcase(os.path.realpath(runnable)) if runnable else None

    def check_address(address: object) -> None:
        if isinstance(address, tuple) and len(address) >= 2:
            host, port = address[0], address[1]
            if (host, port) in literal:
                return
            # Docker では、名前解決した後のコンテナのアドレスが渡ってくる
            if mode is Mode.DOCKER and port in ports and _is_private(str(host)):
                return
        raise ForbiddenTargetError(f"{role} の接続を止めました: {address!r}")

    def check_path(event: str, path: object) -> None:
        if root and isinstance(path, (str, bytes, os.PathLike)):
            full = os.path.realpath(os.fsdecode(path))
            if full == root or full.startswith(root + os.sep):
                return
        raise ForbiddenOperationError(f"{role} のファイル変更を止めました: {event} {path!r}")

    def hook(event: str, args: tuple) -> None:
        if event == "open":
            if program and isinstance(args[0], int):
                return  # 起動したプロセスとのパイプ。ファイルなら、番号を得る時に、パスで調べてある
            if _is_write(args[1], args[2]):
                check_path(event, args[0])
        elif event == "socket.connect":
            check_address(args[1])
        elif event in ("socket.sendto", "socket.sendmsg"):
            # 接続済みの TCP は宛先が None になる。宛先つきの送信（UDP など）だけを調べる
            if args[1] is not None:
                check_address(args[1])
        elif event in _NAME_EVENTS:
            if args[0] not in names:
                raise ForbiddenTargetError(f"{role} の名前解決を止めました: {args[0]!r}")
        elif event in _SPAWN_EVENTS:
            if program and event in _SPAWN_WITH_PATH and _same_file(args[0], program):
                return
            raise ForbiddenOperationError(f"{role} のプロセス起動を止めました: {event}")
        elif event in _FILE_CHANGE_EVENTS:
            for path in args[:_FILE_CHANGE_EVENTS[event]]:
                check_path(event, path)

    return hook


def arm(role: str, mode: Mode, writable: Path | None = None, runnable: Path | None = None) -> None:
    """監視を有効にする。イベントループを作った後に、1 回だけ呼ぶ。"""
    global _armed
    if _armed:
        raise RuntimeError("監視はすでに有効です")
    sys.dont_write_bytecode = True
    sys.addaudithook(build_hook(role, mode, writable, runnable))
    _armed = True
