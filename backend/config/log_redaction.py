"""What may leave the process in a log line.

An allowlist, not a list of secrets: an ``extra=`` field is written only when it is a number or a flag, or
its name is listed here; an exception is written as its class and stack frames, never its message; and
Celery's own records lose task arguments, return values and error text. Whatever text remains is scrubbed
of addresses, tokens, query strings and capability paths.
"""
import copy
import linecache
import logging
import re
import sys

FIELDS = frozenset("""
action adapter alias archive_path area audience audit_action audit_event_uuid bucket by_code callback
capability cause change channel charge check_key cleanup code command credential_type currency db_code dropped_fields email_fingerprint error error_class
error_code error_codes error_type evidence_type event event_type exception_class exception_type failed failure_code
failure_type failure_types family fault feature field final_outcome fn hook item job key kind method mode model needed_by notice
object_key operation origin outcome owner_kind panel participant_asset pass path phase platform_setting
previous_status primary_error_code provider reason released_hold receiver report_key request role route run_attempt scope secret_field setting source stage
staging_outcome status status_code status_counts step stream strict subject_type sweep table task_key task_name
telemetry_kind total trace unsaved view_name work_kind
""".split())
# The names callers use for the class of an exception.
CLASS_FIELDS = ("error_class", "error_type", "exception_class", "exception_type", "failure_type")
_ID_SUFFIXES = ("_id", "_ids", "_id_snapshot")
_CELERY_DATA = ("id", "name", "runtime", "eta")
REMOVED = "[removed]"

_SCRUBBERS = (
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "[address]"),
    (re.compile(r"(?i)\b(bearer|token|basic)\s+[A-Za-z0-9._~+/=-]{8,}"), r"\1 [removed]"),
    (re.compile(r"eyJ[\w-]+\.[\w-]+\.[\w-]+"), REMOVED),
    (re.compile(r"\?[^\s'\"<>?]*=[^\s'\"<>]*"), "?[removed]"),
)
_SQLSTATE = re.compile(r"[0-9A-Z]{5}")
_TIMESTAMP = re.compile(r"\d{4}-\d\d-\d\d[T ][\d:.+-]+Z?")
_IDENTIFIER = re.compile(r"[\w.-]{1,200}")
_EXCEPTION_REPR = re.compile(r"([A-Za-z_][\w.]*)\(.*", re.DOTALL)


def redact(text: str) -> str:
    """Strip calendar, display-screen, confirmation and media capabilities out of any logged text."""
    from apps.events.middleware import redact_bearer_uri
    from apps.makerspaces.confirmation_secrets import redact_confirmation_credentials
    from apps.integrations.notification_media_secrets import redact_media_uri

    return redact_media_uri(redact_confirmation_credentials(redact_bearer_uri(text)))


def scrub(text: str) -> str:
    text = redact(text)
    for pattern, replacement in _SCRUBBERS:
        text = pattern.sub(replacement, text)
    return text


def _is_plain(value):
    return value is None or isinstance(value, (bool, int, float))


def _clean(value):
    if _is_plain(value):
        return value
    if isinstance(value, dict):
        return {str(key): _clean(item) for key, item in value.items() if _allowed(str(key), item)}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_clean(item) for item in value]
    if isinstance(value, BaseException):
        return type(value).__name__
    return scrub(str(value))


def _allowed(key, value):
    return (_is_plain(value) or key in FIELDS or key.endswith(_ID_SUFFIXES)
            or (isinstance(value, str) and _TIMESTAMP.fullmatch(value) is not None))


def extra_fields(record, standard):
    """The ``extra=`` entries of a record that may be written."""
    fields = {}
    for key, value in record.__dict__.items():
        if key in standard or key.startswith("_"):
            continue
        if key == "data" and record.name.startswith("celery") and isinstance(value, dict):
            fields[key] = {name: _clean(value[name]) for name in _CELERY_DATA if name in value}
        elif _allowed(key, value):
            fields[key] = _clean(value)
    return fields


def failure_fields(record):
    """Class (and database code) of the exception being handled while this line is logged, never its text.

    Called from a handler filter, where logging catches nothing: whatever goes wrong here may cost these two
    fields, never the line or the code that logs it."""
    try:
        error = (record.exc_info or sys.exc_info())[1]
        if error is None or record.levelno < logging.WARNING:
            return {}
        from apps.core.db import sqlstate

        fields, code = {}, sqlstate(error)
        if isinstance(code, str) and _SQLSTATE.fullmatch(code):  # any exception may carry such an attribute
            fields["db_code"] = code
        if not record.exc_info and not any(getattr(record, name, None) for name in CLASS_FIELDS):  # a traceback names it
            fields["error_class"] = type(error).__name__
        return fields
    except Exception:  # noqa: BLE001 - see above
        return {}


def failure_suffix(record) -> str:
    """The same facts for the plain format, which writes no other ``extra=`` field."""
    return "".join(f" {name}={_clean(getattr(record, name))}" for name in (*CLASS_FIELDS, "db_code")
                   if getattr(record, name, None))


def _celery_context(context):
    """Celery formats its task messages from this dict: keep who and how long, drop what was said."""
    safe = {}
    for key, value in context.items():
        if key in _CELERY_DATA or key == "description" or _is_plain(value):
            safe[key] = value
        else:
            match = _EXCEPTION_REPR.fullmatch(str(value)) if key == "exc" else None
            safe[key] = match[1] if match else REMOVED
    return safe


def _argument(value, *, celery):
    if isinstance(value, BaseException):
        return type(value).__name__
    if celery and not _is_plain(value) and not (isinstance(value, str) and _IDENTIFIER.fullmatch(value)):
        return REMOVED
    return value


def safe_message(record) -> str:
    celery = record.name.startswith("celery")
    clean = copy.copy(record)  # other handlers keep the record as it was logged
    if isinstance(clean.msg, BaseException):
        clean.msg = type(clean.msg).__name__
    if isinstance(clean.args, dict):
        clean.args = _celery_context(clean.args) if celery else {
            key: _argument(value, celery=False) for key, value in clean.args.items()}
    elif clean.args:
        clean.args = tuple(_argument(value, celery=celery) for value in clean.args)
    try:
        return scrub(clean.getMessage())
    except Exception:  # noqa: BLE001 - a bad format string must not print its arguments
        return scrub(str(clean.msg))


def _frames(traceback):
    lines = []
    while traceback is not None:
        code, number = traceback.tb_frame.f_code, traceback.tb_lineno
        lines.append(f'  File "{code.co_filename}", line {number}, in {code.co_name}')
        source = linecache.getline(code.co_filename, number or 0).strip()
        if source:
            lines.append(f"    {source}")
        traceback = traceback.tb_next
    return lines


def safe_exception(exc_info) -> str:
    """Class names and frames of the exception and what caused it; never a message."""
    _, error, traceback = exc_info
    blocks, seen = [], set()
    name = exc_info[0].__name__ if exc_info[0] else "Exception"
    while True:
        blocks.append("\n".join(["Traceback (most recent call last):", *_frames(traceback), name]))
        seen.add(id(error))
        error = error.__cause__ or (None if error.__suppress_context__ else error.__context__) if error else None
        if error is None or id(error) in seen:
            return scrub("\n\nraised while handling:\n\n".join(blocks))
        name, traceback = type(error).__name__, error.__traceback__
