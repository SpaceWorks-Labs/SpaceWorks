"""CX11A dispatch uses CX2's actual browser/native authentication and SQL guard."""
from contextlib import contextmanager
from unittest.mock import patch
from uuid import uuid4

from django.core.cache import cache
from django.db import connection
from django.urls import reverse

from apps.makerspaces.capabilities import FEATURES
from tests.modules.switch_matrix_helpers import dependents_closure
from tests.modules.switch_matrix_object_contracts_events import OPERATIONS, route_kwargs
from tests.modules import switch_matrix_object_helpers as shared
from tests.modules.switch_matrix_object_helpers import response_pair, retained, rolled_back
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot, world


@contextmanager
def no_writes(*, http=False):
    """Remember rejected SQL even if a fail-safe service catches AssertionError.

    HTTP keeps CX2's real auth heartbeat exemption; service calls have no such
    exemption and install the shared SQL detector directly on the connection.
    """
    attempted, guard = [], shared._no_write
    def recording(execute, sql, params, many, context):
        try:
            return guard(execute, sql, params, many, context)
        except AssertionError:
            attempted.append(sql)
            raise
    try:
        if http:
            with patch.object(shared, "_no_write", recording), shared.no_domain_writes():
                yield
        else:
            with connection.execute_wrapper(recording):
                yield
    finally:
        assert attempted == [], attempted


def no_domain_writes():
    return no_writes(http=True)


def send(client, operation, objects):
    cache.clear()
    def value_of(value):
        if isinstance(value, str) and value.startswith("$"):
            return objects[value[1:]].pk
        if isinstance(value, list):
            return [value_of(item) for item in value]
        return value
    data = {key: value_of(value) for key, value in operation.body}
    if operation.command:
        data["operation_id"] = str(uuid4())
    headers = {"HTTP_IDEMPOTENCY_KEY": data["operation_id"]} if "operation_id" in data else {}
    return getattr(client, operation.method.lower())(
        reverse(operation.name, kwargs=route_kwargs(operation, objects)), data, format="json", **headers)


def disable(space, key):
    feature = "." in key
    field = "enabled_features" if feature else "enabled_modules"
    original = list(getattr(space, field))
    removed = {key} if feature else {key} | dependents_closure(key)
    if feature:
        while True:
            children = {name for name, definition in FEATURES.items() if set(definition.requires_features) & removed}
            if children <= removed:
                break
            removed |= children
    from apps.core.lock_order import makerspace_write_boundary

    with makerspace_write_boundary((space.pk,), role="write", pii_tenants=()):
        setattr(space, field, sorted(set(original) - removed))
        space.save(update_fields=[field])
    return field, original


def expected_on(client, operation, objects):
    with rolled_back():
        response = send(client, operation, objects)
        assert response_pair(response) == (operation.status, operation.code), (operation, getattr(response, "data", None))


def concealed_foreign(client, operation, objects, *, native):
    with no_domain_writes():
        response = send(client, operation, objects)
    # 494/524: a real native grant keeps its fixed tenant selection refusal.
    # 506/524: real browser event-ID surfaces uniformly refuse missing/foreign.
    # 481/494: makerspace/object-scoped browser reads conceal absent standing.
    expected = operation.foreign_native if native else operation.foreign_browser
    assert response_pair(response) == expected, (operation, getattr(response, "data", None))
    if operation.target == "event":
        from types import SimpleNamespace
        with no_domain_writes():
            missing = send(client, operation, {**objects, "event": SimpleNamespace(pk=2147483647)})
        assert response_pair(missing) == expected
        if not native:
            assert missing.content == response.content  # 506: byte-identical browser refusals


def refused_without_a_browser(client, foreign, space, key, operation, objects):
    """A browser-only read refuses a device its own staff and a stranger the same way whatever the switch says."""
    def refused():
        with no_domain_writes():
            response = send(client, operation, objects)
        assert response_pair(response) == (403, "full_session_required"), (operation, getattr(response, "data", None))
        concealed_foreign(foreign, operation, objects, native=True)

    refused()
    field, original = disable(space, key)
    refused()
    setattr(space, field, original)
    space.save(update_fields=[field])
    refused()


def run_case(case):
    index, key, native = case
    operation = OPERATIONS[index]
    space, client, foreign, objects = world(native)
    if not native and operation.target == "event":
        from tests.accounts.superadmin_parity_helpers import bearer
        foreign = bearer(foreign.handler._force_user)
    if native and operation.browser_only:
        refused_without_a_browser(client, foreign, space, key, operation, objects)
        return
    # Admission is OR, not AND: establish each alternative's standalone on/off
    # proof. Otherwise disabling one would correctly leave the surface enabled.
    if key in operation.alternatives:
        for alternative in operation.alternatives:
            if alternative != key:
                disable(space, alternative)
    kept = {name: row for name, row in objects.items() if name != "space"}
    before, rows = domain_snapshot(), retained(kept)
    expected_on(client, operation, objects)
    concealed_foreign(foreign, operation, objects, native=native)
    assert domain_snapshot() == before
    assert retained(kept) == rows

    field, original = disable(space, key)
    with no_domain_writes():
        response = send(client, operation, objects)
    code = operation.feature_code if "." in key else operation.module_code
    assert response_pair(response) == (404, code), (case, getattr(response, "data", None))
    if code in {"feature_disabled", "module_disabled"}:
        assert response.data["feature" if "." in key else "module"] == key
    concealed_foreign(foreign, operation, objects, native=native)
    assert domain_snapshot() == before
    assert retained(kept) == rows

    setattr(space, field, original)
    space.save(update_fields=[field])
    assert domain_snapshot() == before
    expected_on(client, operation, objects)
    concealed_foreign(foreign, operation, objects, native=native)
    assert domain_snapshot() == before
    assert retained(kept) == rows
