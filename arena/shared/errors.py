"""安全境界の違反を表す例外。"""


class ArenaSecurityError(RuntimeError):
    """安全境界に触れたため、処理を止めた。"""


class ForbiddenTargetError(ArenaSecurityError):
    """許可していない宛先へ送ろうとした。"""


class ForbiddenOperationError(ArenaSecurityError):
    """許可していないファイル変更やプロセス起動をしようとした。"""
