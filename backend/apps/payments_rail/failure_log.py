"""One log line for a failed provider call (decision 2211).

Only our own ids, the exception class and the provider's error code: never the exception
message, which can carry key fragments or a payer's details. The values are in the message
as well as in `extra`, because the default handler prints the message alone.
"""

import re

_CODE = re.compile(r"[A-Za-z0-9_.-]{1,64}")


def _cause_and_code(exc):
    """Follow `raise ... from` to the provider's own error, which carries the code."""
    cause, code = exc, ""
    while cause is not None:
        value = getattr(cause, "code", None)
        if isinstance(value, str) and _CODE.fullmatch(value):
            code = value
        if cause.__cause__ is None:
            return cause, code
        cause = cause.__cause__


def log_provider_failure(logger, event, exc, **ids):
    cause, code = _cause_and_code(exc)
    fields = {**ids, "error_class": type(cause).__name__, "error_code": code}
    logger.warning("%s %s", event, " ".join(f"{key}={value}" for key, value in fields.items()), extra=fields)
