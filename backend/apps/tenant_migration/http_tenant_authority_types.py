"""Authority declared for one tenant HTTP write method."""

from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class WriteAuthority:
    authority: str | tuple[str, ...] | None
    check: Callable | None = None
    reason: str = ""

    def __post_init__(self):
        if self.authority is None and not self.reason.strip():
            raise ValueError("Membership-only authority requires an explicit reason.")
        if self.check is not None and not callable(self.check):
            raise ValueError("The pre-dispatch check must be callable.")
        if self.authority is not None and (not self.authority or self.check is None):
            raise ValueError("An operation authority requires a pre-dispatch check.")
