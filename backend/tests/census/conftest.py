"""Census probes use explicit external-service doubles; real DNS must fail fast."""
from contextvars import ContextVar
from unittest.mock import patch

import pytest

from tests.tenant_migration.source_ready import STARTS


def pytest_addoption(parser):
    parser.addoption("--inv-qualify", action="store", default="",
                     help="D07 inventory programme: lane letter(s) (a..f, comma separated) or `all` whose cases are parametrized "
                          "for qualification; empty = pinned mode (decision 1105). The inv_qualify*.flag files are inert.")


def pytest_configure(config):
    from tests.census.inv_pins_D07 import set_qualify
    set_qualify(config.getoption("--inv-qualify", default=""))


def pytest_collection_modifyitems(config, items):
    """Pinned unfinished-inventory cases (decision 1254(b)) become strict xfails; see open_cases_ratchet."""
    from tests.census.open_cases_ratchet import apply
    apply(items)


_IN_REQUEST = ContextVar("census_in_request", default=False)
# Spaces whose shared gate lock a request of the running test left on the test's connection.
_REQUEST_HELD = ContextVar("census_request_held", default=frozenset())


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item, nextitem):
    """A test that runs in one transaction takes no source-gate lock outside its requests.

    The write services take that lock and hold it to the end of the transaction, so after a world was
    built (or a service called) in it, the guard below refused every request. The gate state is still
    checked and a request locks as in the product. Tests with real transactions are left alone.
    """
    marker = item.get_closest_marker("django_db")
    if (marker and marker.kwargs.get("transaction")) or "transactional_db" in getattr(item, "fixturenames", ()):
        yield
        return
    from apps.tenant_migration import gate_runtime
    from tests.census.gate_guard_census_D13 import request_only
    held = set()
    token = _REQUEST_HELD.set(held)
    try:
        with patch.object(gate_runtime, "acquire_shared",
                          request_only(gate_runtime.acquire_shared, _IN_REQUEST.get, held)):
            yield
    finally:
        _REQUEST_HELD.reset(token)


@pytest.fixture(autouse=True)
def census_http_gate_lock_guard(monkeypatch):
    from django.test.client import ClientHandler
    from tests.census.gate_guard_census_D13 import assert_no_gate_locks
    dispatch = ClientHandler.__call__

    def guarded(handler, environ):
        assert_no_gate_locks(_REQUEST_HELD.get())
        from tests.census.lock_watch_census_D07 import fail_fast_on_self_blocking
        token = _IN_REQUEST.set(True)
        try:
            with fail_fast_on_self_blocking():
                return dispatch(handler, environ)
        finally:
            _IN_REQUEST.reset(token)

    monkeypatch.setattr(ClientHandler, "__call__", guarded)


@pytest.fixture(autouse=True)
def census_no_timed_usage_flush(monkeypatch):
    """Without Redis the channel-usage buffer writes ChannelUsageDay once 60 s have passed since its last flush.

    That timed flush could land between two effect snapshots and read as a replay side effect (decision 1539).
    Census probes that need the rows call `flush_local_buffer()` explicitly, which this does not affect.
    """
    monkeypatch.setattr("apps.accounts.channel_usage.LOCAL_FLUSH_SECONDS", 10 ** 9)


@pytest.fixture(scope="module", autouse=True)
def census_related_seed_baseline(request):
    """Module seeds precede the suite's function-scoped singleton fixture.

    A preceding transactional test flushes migration-seeded rows. Recreate the
    required fence before any census world (related_world, the tenancy
    census's own module-scoped ``world``) creates its first platform account;
    never reopen an existing fence or replace the mapped-write check.
    """
    if not any(name == "world" or name.endswith("_world") for name in request.fixturenames):
        return
    request.getfixturevalue("django_db_setup")
    blocker = request.getfixturevalue("django_db_blocker")
    from apps.encryption.models import PiiGlobalWriteFence
    with blocker.unblock():
        PiiGlobalWriteFence.objects.get_or_create(pk=1)


@pytest.fixture(scope="module", autouse=True)
def census_no_real_dns():
    def blocked(hostname, port, *_args, **_kwargs):
        raise AssertionError(
            f"Census real DNS is blocked: {hostname}:{port}; "
            "stub resolution at the census factory boundary."
        )

    with patch("socket.getaddrinfo", side_effect=blocked) as resolver:
        yield resolver


@pytest.fixture(scope="module", autouse=True)
def census_station_pin_pepper():
    """Station/kiosk PINs refuse to mint without a >=32-byte pepper (503 station_secret_unavailable).

    The deployment installs one; the census world is a configured deployment, so the control that must be
    admitted for a home station route can rotate/reveal. Only an unset pepper is filled; a set one is kept.
    """
    from django.conf import settings

    if len(str(getattr(settings, "EVENT_STATION_PIN_PEPPER", "") or "").encode("utf-8")) >= 32:
        yield
        return
    with pytest.MonkeyPatch.context() as patcher:
        patcher.setattr(settings, "EVENT_STATION_PIN_PEPPER", "census-station-pin-pepper-0123456789abcdef")
        yield


@pytest.fixture(autouse=True)
def census_object_world_case_isolation(request):
    """Every case over the module-scoped D07 ``object_world`` starts from the rows the database really holds.

    pytest-django rolls each TEST back, but the module world lives on in Python: D02's `_SEEDED` markers still say
    "this family is seeded" for rows that no longer exist, and the held model instances keep the versions (Event,
    config, ...) the previous case's writers left behind, so the same case passes in one order and answers
    `stale_version` in another. Forget the markers and reload every held row, once per case.
    """
    if "object_world" not in request.fixturenames:
        yield
        return
    world = request.getfixturevalue("object_world")
    request.getfixturevalue("db")
    from django.core.exceptions import ObjectDoesNotExist
    from tests.census.adapters import d02_workflow_worlds
    d02_workflow_worlds._SEEDED.clear()
    held = [world.home, world.away, world.actor, *(row for rows in world.rows.values() for row in rows.values())]
    for row in held:
        try:
            row.refresh_from_db()
        except (ObjectDoesNotExist, ValueError):
            pass
    yield
    d02_workflow_worlds._SEEDED.clear()


@pytest.fixture(autouse=True)
def _census_server_can_move(monkeypatch):
    """Census probes follow the move routes; the readiness check has its own tests (decision 2399)."""
    for name in STARTS:
        monkeypatch.setattr(f"apps.tenant_migration.{name}", lambda _space: None)
