"""Why a self-host move step is refused: a typed 409 the screens and /control/ show."""
from rest_framework.exceptions import APIException

from .preflight import SourcePreflightError


class MoveConflict(APIException):
    status_code = 409

    def __init__(self, code, detail):
        super().__init__({"detail": detail, "code": code}, code)
        self.code = code  # run_export records it as the move's failure_code


def require_source(check, makerspace):
    """Refuse a move this server cannot make before anything is recorded or frozen."""
    try:
        check(makerspace)
    except SourcePreflightError as exc:
        raise MoveConflict(exc.code, exc.detail) from None
