"""Opt-in pytest plugin: observe which quota admission sites a test run drives.

Used to derive the cited proofs in ``creator_joins_census_D01.json`` from real executions,
not guesses: pass this file's path FIRST, explicitly, with ``-rA``
(``pytest tests/census/spy_creator_joins_census_D01.py <1-10 explicit test files> -rA``); an explicit path is collected
even though the name has no ``test_`` prefix, so importing it installs the observer. For every call of
a quota admission helper it records the admission site (first ``apps`` frame outside the
shared quota modules, same rule as ``creator_sites_census_D01``), the creator root (outermost
``apps`` frame), the limit key and whether the call refused or admitted. Only tests that
passed are kept. A helper observation is only a candidate inside an explicit ``quota_attempt`` or a
known HTTP creator dispatch. The checked attempt verifies the exact typed response and every domain
row before emitting ``CJSPY2``; automatic admissions also need the declared success status and count.
``CJRESULT2`` binds the observation to this process/run and a passing test call, including parameters.
Setup/teardown, arbitrary exceptions and untyped refusal values earn no quota proof.

Nothing is patched: ``sys.monitoring`` (Python 3.12+) only observes the helpers' code objects,
so the behaviour under test is unchanged. The plugin is never loaded by default.
"""
import importlib
import sys

from _pytest.reports import TestReport
from rest_framework.views import APIView
from tests.census.creator_sites_census_D01 import HELPERS, IMPLIED_KEYS, WRAPPER_FILES, transport_of
from tests.census.creator_observations_census_D01 import ATTEMPT, current_test, emit, typed_refusal, explicit_batch
from tests.census.http_observer_census_D01 import begin, end, candidate_state

TOOL = 4
REFUSAL_VALUES = {
    "extra_quota_allows": lambda value: value is False,
    "reserve_notification_quota": lambda value: value is False,
    "platform_refusal": lambda value: value is not None,
    "channel_refusal": lambda value: value is not None,
    "rail_refusal": lambda value: value is not None,
}
# The view converts this gate's False result to a typed HTTP response. The
# attempt must still verify the actual response and unchanged domain rows.
RETURN_REFUSAL_CONTRACTS = {
    ("reserve_notification_quota", "integrations/views.py::TelegramTestAlertView.post", "telegram"):
        (400, "notification_quota_exceeded"),
}
MODULES = (
    "apps.makerspaces.limits_check", "apps.makerspaces.limits_reservations", "apps.makerspaces.limits_uploads",
    "apps.makerspaces.storage_reservations", "apps.managed_hosting.extra_quotas",
    "apps.managed_hosting.space_quotas", "apps.managed_hosting.platform_limits",
)
_codes = {}
REPORT_CODE = TestReport.from_item_and_call.__func__.__code__
DISPATCH_CODE = APIView.dispatch.__code__


def _rel(path):
    path = path.replace("\\", "/")
    index = path.rfind("/apps/")
    return path[index + len("/apps/"):] if index >= 0 else None


def _qual(code):
    return ".".join(p for p in code.co_qualname.split(".") if not p.startswith("<"))


def _key(code, frame):
    for name in ("key", "channel"):
        value = frame.f_locals.get(name)
        if isinstance(value, str):
            return value
    if code.co_name == "charge_upload":
        kind = frame.f_locals.get("kind")
        return "storage_evidence_bytes" if kind == "evidence" else "storage_public_images_bytes"
    implied = IMPLIED_KEYS.get(code.co_name, ())
    # A wrapper checking multiple keys cannot credit its first key for another's refusal.
    return implied[0] if len(implied) == 1 else None


def _observe(code, exception=None, *, refused_return=False):
    frame = sys._getframe(2)
    while frame is not None and frame.f_code is not code:
        frame = frame.f_back
    candidates = ATTEMPT.get()
    if frame is None or current_test() is None or candidates is None:
        return
    key, site, root = _key(code, frame), None, None
    if key is None:
        return
    refusal = typed_refusal(exception, key) if exception is not None else None
    if exception is not None and refusal is None:
        return
    walker = frame.f_back
    while walker is not None:
        rel = _rel(walker.f_code.co_filename)
        if rel is not None:
            decorated = walker.f_locals.get("function") if walker.f_code.co_name == "wrapped" else None
            if site is None and rel == "makerspaces/storage_reservations.py" and callable(decorated):
                site = (_rel(decorated.__code__.co_filename), _qual(decorated.__code__))
            elif site is None and rel not in WRAPPER_FILES:
                site = (rel, _qual(walker.f_code))
            qual = _qual(walker.f_code)
            # Middleware and the notification cutover decorator wrap the creator.
            if (not rel.endswith(("middleware.py", "urls.py")) and "/middleware" not in rel
                    and not qual.split(".", 1)[0].endswith("Middleware")
                    and (rel, qual) != ("integrations/notification_cutover.py", "guarded.decorate.wrapped")):
                root = (rel[:-3].replace("/", ".").removesuffix(".__init__"), qual)
        walker = walker.f_back
    if site is not None:
        root = "::".join(root or (site[0][:-3].replace("/", "."), site[1]))
        site = "::".join(site)
        if refused_return:
            refusal = RETURN_REFUSAL_CONTRACTS.get((code.co_name, site, key))
            if refusal is None:
                return
        record = {"site": site, "key": key, "root": root,
                  "transport": transport_of(root), "refusal": list(refusal) if refusal else None,
                  **candidate_state(frame, key)}
        if record not in candidates:
            candidates.append(record)


def _on_return(code, offset, value):
    if code is DISPATCH_CODE:
        end(value)
        return
    if code is REPORT_CODE:
        emit("CJRESULT2", {"nodeid": value.nodeid, "when": value.when, "outcome": value.outcome})
        return
    if code in _codes:
        predicate = REFUSAL_VALUES.get(code.co_name)
        _observe(code, refused_return=predicate is not None and predicate(value))


def _on_unwind(code, offset, exception):
    if code is DISPATCH_CODE:
        end()
        return
    if code not in _codes:
        return
    _observe(code, exception)


def _on_start(code, offset):
    if code is DISPATCH_CODE:
        frame = sys._getframe(1)
        while frame is not None and frame.f_code is not code:
            frame = frame.f_back
        if frame is not None:
            begin(frame.f_locals.get("self"), getattr(frame.f_locals.get("request"), "method", None))


def install():
    files = explicit_batch(sys.argv[1:])
    emit("CJBATCH2", {"files": files})
    mon = sys.monitoring
    mon.use_tool_id(TOOL, "creator-joins-spy")
    mon.register_callback(TOOL, mon.events.PY_RETURN, _on_return)
    mon.register_callback(TOOL, mon.events.PY_UNWIND, _on_unwind)
    mon.register_callback(TOOL, mon.events.PY_START, _on_start)
    mon.set_local_events(TOOL, REPORT_CODE, mon.events.PY_RETURN)
    mon.set_local_events(TOOL, DISPATCH_CODE, mon.events.PY_START | mon.events.PY_RETURN)
    for module_name in MODULES:
        module = importlib.import_module(module_name)
        for name in (HELPERS - {"reserved_presign"}) | {"reserve"}:  # the decorator factory runs at import
            function = getattr(module, name, None)
            code = getattr(getattr(function, "__wrapped__", function), "__code__", None)
            if code is not None and code.co_filename.replace("\\", "/").endswith(module_name.replace(".", "/") + ".py"):
                _codes[code] = name
                mon.set_local_events(TOOL, code, mon.events.PY_RETURN)
    mon.set_events(TOOL, mon.events.PY_UNWIND)


install()
