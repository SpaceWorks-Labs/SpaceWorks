"""Decision 2478: a page for the full browser session asks for it before it looks anything up.

Otherwise a phone or a token learns from "404 or 403" which records exist. Worked out from the routes, like
`test_writes_ask_like_reads.py`, so a new guarded page is held to it without being listed. Each address is asked three
times: with this person's own space and records, with those of another space, and with numbers nobody has.

Pages that guard only SOME of their records decide by the record (an ordinary ledger entry or report schedule opens on a
phone), so they look first; for those a foreign and a missing record must still read the same.
"""
import functools
import re
from uuid import UUID

import pytest
from django.urls import resolve
from rest_framework.test import APIRequestFactory, force_authenticate
from rest_framework.throttling import SimpleRateThrottle

from apps.apiclients.models import ApiClient
from apps.events.models import EventRegistration
from tests.api_r2.mobile_api_rows import ROOT, operations, row_for
from tests.api_r2.native_session_checks import ALWAYS, FULL, OWN, SOMETIMES, view_checks
from tests.api_r2.session_clients import staff_client
from tests.api_r2.spa_staff_routes import match_for
from tests.bookings.test_booking_private_answers import _application, _booking
from tests.events.checkin_helpers import make_event, make_member, make_space, make_staff
from tests.return_helpers import make_user

pytestmark = [pytest.mark.django_db(transaction=True),
              pytest.mark.skipif(not (ROOT / "frontend" / "openapi-schema.json").exists(), reason="needs a full checkout")]
MISSING = 987654
REFUSED = (403, "full_session_required")


@functools.lru_cache(None)
def _guarded():
    """[(method, path, match, {check: how}, platform page?)] of every operation with a session check."""
    found = []
    for method, path, operation in operations():
        match = match_for(path)[1]
        view = getattr(match.func, "view_class", None) or getattr(match.func, "cls", None)
        actions = getattr(view, "actions", None) or getattr(match.func, "actions", None) or {}
        checks = view_checks(view, actions.get(method.lower(), method.lower()), method)
        if checks.get(FULL) or checks.get(OWN) == ALWAYS:
            found.append((method, path, match, checks, row_for(method, path, operation) is None))
    return found


@pytest.fixture
def places(monkeypatch):
    """{"own", "foreign", "missing"}: the numbers that fill an address, and the person of the own space."""
    monkeypatch.setattr(SimpleRateThrottle, "allow_request", lambda *args: True)
    filled = {}
    for name in ("own", "foreign"):
        space = make_space(f"lookup-{name}")
        member, event = make_member(space, f"lookup-{name}-member"), make_event(space)
        row = EventRegistration.objects.create(event=event, member=member, name="Asha", email=f"{name}@example.test")
        filled[name] = {"makerspace_id": space.pk, "events": event.pk, "event-registrations": row.pk,
                        "bookings": _booking(space, member)[0].pk, "membership-requests": _application(space, member)[0].pk,
                        "user_id": member.pk, "event_id": event.pk, "space": space, "member": member}
    filled["missing"] = {key: MISSING for key in filled["own"]}
    return filled


def _address(path, numbers, match):
    def fill(found):
        name = found.group(1)
        if name == "id":
            before = path[:found.start()].rstrip("/").rsplit("/", 1)[-1]
            return str(numbers.get(before, MISSING))
        if name in numbers:
            return str(numbers[name])
        value = match.kwargs.get(name)
        return str(UUID(int=7)) if isinstance(value, UUID) else str(MISSING) if isinstance(value, int) else "payment-reconciliation"
    return re.sub(r"\{([^}]*)\}", fill, path)


def _told(answer):
    data = getattr(answer, "data", None) or {}
    return answer.status_code, str(data.get("code", "")), str(data.get("detail", ""))


def test_every_guarded_page_asks_before_it_looks(places):
    """The pages themselves, without the layers in front of them: an app connection gets one answer for all three."""
    staff, member = make_staff(places["own"]["space"], "lookup-staff"), places["own"]["member"]
    root, told, seen = make_user("lookup-root", role="superadmin"), {}, 0
    for method, path, match, checks, of_platform in _guarded():
        if ALWAYS not in (checks.get(FULL), checks.get(OWN)):
            continue
        person, found = root if of_platform else member if "/member/" in path else staff, {}
        here = {**places["missing"], "makerspace_id": places["own"]["makerspace_id"]}
        for name, numbers in {**places, "missing here": here}.items():
            address = _address(path, numbers, match)
            key = str(UUID(int=7))
            request = getattr(APIRequestFactory(), method.lower())(
                address, {"operation_id": key}, format="json", HTTP_IDEMPOTENCY_KEY=key)
            force_authenticate(request, person)
            request.api_client = ApiClient(client_id="lookup", label="Lookup")
            at = resolve(address)
            request.resolver_match = at
            found[name] = _told(at.func(request, **at.kwargs))
        seen += 1
        # An address that names a space answers 404 to staff of another one, like for a space that does not exist.
        named = "{makerspace_id}" in path and "/member/" not in path
        alike = {found["own"], found["missing here"]} if named else set(found.values())
        if len(alike) != 1 or found["own"][:2] != REFUSED or found["foreign"] != found["missing"]:
            told[f"{method} {path}"] = found
    assert told == {}, "\n".join(f"{key}: {value}" for key, value in told.items())
    assert seen > 80


@pytest.mark.parametrize("kind", ["phone", "pat", "oauth"])
def test_a_phone_and_a_token_learn_of_no_record_elsewhere(places, monkeypatch, kind):
    """Over HTTP. The layers that bind a phone or a token to its space answer first for an address outside it, with the same
    words for a foreign and for a missing one; inside the space a missing record reads like a stored one."""
    space = places["own"]["space"]
    here = {**places["missing"], "makerspace_id": space.pk}
    told, reached, asked = {}, 0, 0
    for method, path, match, checks, of_platform in _guarded():
        if of_platform or (kind == "phone" and not checks.get(FULL)):
            continue  # a person's own money opens on their own phone (decision 2458)
        if asked % 25 == 0:  # one credential may send 120 requests a minute, and each address is asked four times
            client = staff_client(kind, make_staff(space, f"lookup-staff-{asked}"), space, monkeypatch)
        asked += 1
        found = {name: _told(client.generic(method, _address(path, numbers, match), "{}", content_type="application/json"))
                 for name, numbers in {**places, "missing here": here}.items()}
        guarded = checks.get(FULL) == ALWAYS or (kind != "phone" and checks.get(OWN) == ALWAYS)
        reached += found["own"][:2] == REFUSED
        if found["foreign"] != found["missing"] or (
                guarded and "{makerspace_id}" in path and found["own"] != found["missing here"]):
            told[f"{method} {path}"] = found
    assert told == {}, "\n".join(f"{key}: {value}" for key, value in told.items())
    assert reached > 20


def test_the_pages_that_look_first_are_known():
    """Each of these guards only some of its records or only some of its columns, so the record decides."""
    found = {re.sub(r"^/api/v1/admin/(makerspace/\{makerspace_id\}/)?", "", path) for _m, path, _match, checks, of_platform in _guarded()
             if not of_platform and checks.get(FULL) == SOMETIMES and checks.get(OWN) != ALWAYS}
    others = {path for path in found if not path.startswith(("analytics/", "reports/", "report-schedules/", "audit-verifications"))}
    assert others == {
        "event-registrations/{id}/answers/", "area-overview/{section}", "finance/summary", "finance/entries",
        "finance/entries/{entry_id}", "finance/entries/{entry_id}/receipt-url", "finance/entries/{entry_id}/void",
        "finance/events/{event_id}/linked"}
