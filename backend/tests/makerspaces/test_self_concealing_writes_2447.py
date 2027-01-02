"""The write routes that answer a stranger themselves: the gate lets the handler run, so the handler must refuse
alike for a space that is missing, not theirs, hidden or paused, before it writes or sends anything."""
import re

import pytest
from django.core import mail
from django.core.cache import cache
from django.db import connection
from django.utils import timezone

from apps.events import orders_quote
from apps.makerspaces import guardian_link, guest_pass_sponsoring, volunteer_hours
from apps.makerspaces.models import Makerspace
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
    from apps.makerspaces.models import MakerspaceMembership
    MakerspaceMembership.objects.create(makerspace=elsewhere, user=member_elsewhere, status="active")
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
