"""The write routes that answer a stranger themselves: the gate lets the handler run, so the handler must refuse
alike for a space that is missing, not theirs, hidden or paused, before it writes or sends anything."""
import re
from collections import Counter

import pytest
from django.core import mail
from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.throttling import SimpleRateThrottle

from apps.events import orders_quote
from apps.makerspaces import guardian_link, guest_pass_sponsoring, volunteer_hours
from apps.makerspaces.models import Makerspace, MakerspaceMembership
from apps.tenant_migration.http_tenant_registry import SAFE_METHODS, SELF_CONCEALING_ROUTES
from apps.tenant_migration.http_tenant_coverage import tenant_write_operations
from tests.api_r2.test_person_credentials import _manager
from tests.events.checkin_helpers import make_event
from tests.makerspaces.test_hidden_space_and_export_1129 import MISSING, _lock
from tests.makerspaces.test_membership_j1 import user
from tests.makerspaces.test_space_relation_routes_r2 import _space
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db

ROUTES = {  # every self-concealing address that takes a write
    "member-sponsored-guests": ("guest-passes/sponsored", {"email": "guest@example.org"}),
    "member-guardian-consents": ("guardian-consents", {"token": "no-such-link"}),
    "member-volunteer-hours": ("volunteer-hours", {"worked_on": "2026-01-01", "minutes": 60, "activity": "x"}),
    "member-event-order-quote": ("events/{event}/orders/quote/", {"seats": []}),
}
SERVICES = ((guest_pass_sponsoring, "invite_guest"), (guardian_link, "claim"), (volunteer_hours, "log_hours"),
            (orders_quote, "build_quote"))
HIDDEN = ("archived", "moved", "suspended", "read_only", "frozen")


def test_the_list_of_self_concealing_writes_is_the_one_covered_here():
    written = {operation.name.rsplit(":", 1)[-1] for operation in tenant_write_operations()
               if operation.method not in SAFE_METHODS} & SELF_CONCEALING_ROUTES
    assert written == set(ROUTES)


def _no_write(execute, sql, params, many, context):
    assert not re.search(r'\b(INSERT\s+INTO|UPDATE\s+"|DELETE\s+FROM)\b', sql, re.I), sql
    return execute(sql, params, many, context)


def _spaces():
    spaces = {"not theirs": _space("sc-open")}
    for state in HIDDEN:
        space = spaces[state] = _space("sc-" + state.replace("_", ""))
    events = {state: make_event(space).pk for state, space in spaces.items()}
    for state in HIDDEN:
        row = Makerspace.objects.filter(pk=spaces[state].pk)
        if state == "archived":
            row.update(archived_at=timezone.now())
        elif state == "moved":
            row.update(lifecycle_state="migrated_out")
        else:
            _lock(spaces[state], state)
    return spaces, events


def test_a_stranger_gets_the_missing_spaces_answer_and_nothing_is_written(monkeypatch):
    spaces, events = _spaces()
    elsewhere = _space("sc-elsewhere")
    member_elsewhere = user("sc-member-elsewhere")
    MakerspaceMembership.objects.create(makerspace=elsewhere, user=member_elsewhere,
                                       assigned_role=elsewhere.roles.get(slug="member"), role="custom")
    callers = {"stranger": user("sc-stranger"), "member of another space": member_elsewhere,
               "staff of another space": _manager(elsewhere)}
    for module, name in SERVICES:
        monkeypatch.setattr(module, name, lambda *args, **kwargs: pytest.fail("a refused request reached a service"))
    told_apart = []
    for who, person in callers.items():
        client = authenticated_client(person)
        for route, (tail, body) in ROUTES.items():
            url = "/api/v1/member/makerspaces/{space}/" + tail
            for data in ({}, body):
                cache.clear()
                with connection.execute_wrapper(_no_write):
                    missing = client.post(url.format(space=MISSING, event=MISSING), data, format="json")
                if person.account_kind == "member":  # a staff account is refused as such, wherever it asks
                    assert (missing.status_code, missing.json()["code"]) == (404, "not_found"), (who, route)
                for state, space in spaces.items():
                    cache.clear()
                    with connection.execute_wrapper(_no_write):
                        answer = client.post(url.format(space=space.pk, event=events[state]), data, format="json")
                    # An open space with a public event says on its public page that it sells: not a secret to keep.
                    public_sale = state == "not theirs" and route == "member-event-order-quote" and (
                        answer.status_code == 403)
                    if not public_sale and (answer.status_code, answer.content) != (
                            missing.status_code, missing.content):
                        told_apart.append((who, route, state, answer.status_code, answer.json().get("code")))
    assert not told_apart, "\n".join(map(str, sorted(set(told_apart))))
    assert mail.outbox == []


def test_a_missing_a_hidden_and_a_paused_space_cost_a_stranger_the_same():
    spaces, events = _spaces()
    client = authenticated_client(user("sc-cost"))
    uneven = []
    for route, (tail, body) in ROUTES.items():
        url = "/api/v1/member/makerspaces/{space}/" + tail
        costs = {}
        for state in ("missing", *HIDDEN):
            space, event = (MISSING, MISSING) if state == "missing" else (spaces[state].pk, events[state])
            cache.clear()
            with CaptureQueriesContext(connection) as queries:
                client.post(url.format(space=space, event=event), body, format="json")
            costs[state] = len(queries)
        if len(set(costs.values())) > 1:
            uneven.append((route, costs))
    assert not uneven, "\n".join(map(str, uneven))


@pytest.mark.parametrize("state", ("suspended", "read_only", "frozen"))
def test_nobody_tied_to_a_paused_space_writes_through_it(state, monkeypatch):
    space = _space(f"sc-tied-{state}".replace("_", "-"))
    event = make_event(space)
    member = user(f"sc-tied-{state}")
    MakerspaceMembership.objects.create(makerspace=space, user=member,
                                       assigned_role=space.roles.get(slug="member"), role="custom")
    callers = {"member": member, "manager": _manager(space)}
    _lock(space, state)
    for module, name in SERVICES:
        monkeypatch.setattr(module, name, lambda *args, **kwargs: pytest.fail("a write passed a paused space"))
    told = {}
    for who, person in callers.items():
        client = authenticated_client(person)
        for route, (tail, body) in ROUTES.items():
            cache.clear()
            with connection.execute_wrapper(_no_write):
                answer = client.post(f"/api/v1/member/makerspaces/{space.pk}/" + tail.format(event=event.pk), body,
                                     format="json")
            told[who, route] = (answer.status_code, answer.json().get("code"))
    assert {status for status, _code in told.values()} <= {403, 404, 423}, told


@pytest.mark.parametrize("state", ("suspended", "read_only", "frozen"))
def test_a_refused_write_of_a_tied_caller_is_counted_once(state, monkeypatch):
    space = _space(f"sc-count-{state}".replace("_", "-"))
    event = make_event(space)
    member = user(f"sc-count-{state}")
    MakerspaceMembership.objects.create(makerspace=space, user=member,
                                       assigned_role=space.roles.get(slug="member"), role="custom")
    callers = {"member": member, "manager": _manager(space)}
    _lock(space, state)
    counted = Counter()
    real = SimpleRateThrottle.allow_request

    def counting(throttle, request, view):
        counted[type(throttle).__name__] += 1
        return real(throttle, request, view)

    monkeypatch.setattr(SimpleRateThrottle, "allow_request", counting)
    twice = []
    for who, person in callers.items():
        client = authenticated_client(person)
        for route, (tail, body) in ROUTES.items():
            cache.clear()
            counted.clear()
            client.post(f"/api/v1/member/makerspaces/{space.pk}/" + tail.format(event=event.pk), body, format="json")
            throttled = route in ("member-sponsored-guests", "member-event-order-quote")
            if set(counted.values()) - {1} or (throttled and not counted):
                twice.append((who, route, dict(counted)))
    assert not twice, "\n".join(map(str, twice))
