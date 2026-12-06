"""Leaks closed by the 0.12.0 API role-scoping audit, one regression each.

See handover/reports/API-ROLE-SCOPING-AUDIT-0.12.0.md for the route matrix. Each test names
the role that used to read or reach something outside its area.
"""
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.events.models import Event, EventRegistration
from apps.machines import supervised
from apps.machines.models import EventInductionLink, Machine
from apps.maintenance.incidents import services as incidents
from apps.maintenance.incidents.models import Incident
from apps.makerspaces.models import Makerspace
from apps.operations.report_registry import REPORT_REGISTRY
from apps.shop.event_offers import staff_rows
from tests.events.checkin_helpers import make_event, register
from tests.events.ticketing_helpers import open_event
from tests.fixed_roles.helpers import staff_account
from tests.fixed_roles.test_api_area_scoping_0120_reports import _reports_space
from tests.machines.certification_helpers import _certification, _machine_type, _manager, _member, _space
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


# Event equipment plan: no exact stock through repeated dry runs (#214b) ---------------------

@pytest.mark.parametrize("counts,quantity,free,expected", [
    (False, 9, 2, "ok"),      # coarse: something is free, the exact figure stays hidden
    (False, 1, 0, "short"),
    (True, 9, 2, "short"),    # inventory viewers keep the exact verdict
    (True, 2, 2, "ok"),
])
def test_plan_totals_never_binary_search_the_free_count(counts, quantity, free, expected):
    from apps.events.equipment_window import _totals
    figures = {7: {"free": free, "lendable": 5, "committed": 0, "back_before_window": 0}}
    rows = _totals([{"product_id": 7, "quantity": quantity}], [{"registration_id": 1, "lines": None}],
                   figures, counts)
    assert rows[0]["status"] == expected and ("free" in rows[0]) is counts


# Shop event offers: drafts are the events area's unpublished work ---------------------------

def _shop_space(slug):
    from tests.shop.helpers import shop_space, switch
    return switch(shop_space(slug, "shop.online", "shop.event_pickup"), modules=("events",))


def test_shop_staff_never_see_draft_events_but_event_staff_do():
    from tests.shop.helpers import manager, shop_manager
    space = _shop_space("scope0120-shop")
    published, draft = open_event(space), open_event(space)
    Event.objects.filter(pk=draft.pk).update(status=Event.Status.DRAFT, title="Secret launch")
    seller = shop_manager(space)
    assert {row["id"] for row in staff_rows(space, seller)} == {published.pk}
    assert {row["id"] for row in staff_rows(space, manager(space))} == {published.pk, draft.pk}
    # The PUT path shares the same event set: a seller cannot attach offers to the draft either.
    from apps.shop.errors import ShopRefused
    from apps.shop.event_offers import set_offers
    with pytest.raises(ShopRefused):
        set_offers(space, draft.pk, [], actor=seller)


# Induction overview: no attendee list without the reader's own induction link ---------------

def _machines_world(slug):
    space = _space(slug, modules=("machines", "events"))
    space.enabled_features = sorted(set(space.enabled_features or [])
                                    | {"machines.induction_events", "machines.supervised_sessions"})
    space.save(update_fields=["enabled_features"])
    laser, lathe = _machine_type(space, "Laser"), _machine_type(space, "Lathe")
    machine = Machine.objects.create(makerspace=space, machine_type=laser, name="Laser A")
    laser_mgr, _ = _manager(space, f"{slug}-laser", laser)
    lathe_mgr, _ = _manager(space, f"{slug}-lathe", lathe)
    return space, laser, lathe, machine, laser_mgr, lathe_mgr


def _attended_event(space, user):
    now = timezone.now()
    event = make_event(space, starts_at=now - timedelta(hours=1), ends_at=now + timedelta(hours=1))
    register(event, user, status=EventRegistration.Status.ATTENDED)
    return event


@pytest.mark.skip(reason="decision 319 addendum / 329: the induction HTTP surface is retired and answers 410 certifications_retired to every call (apps/machines/retired.py)")
def test_induction_overview_hides_attendees_of_events_the_reader_has_no_link_on():
    space, laser, lathe, _machine, laser_mgr, lathe_mgr = _machines_world("scope0120-ind")
    attendee, _ = _member(space, "scope0120-ind-attendee")
    event = _attended_event(space, attendee)
    url = f"/api/v1/admin/makerspaces/{space.pk}/events/{event.pk}/induction"
    unlinked = authenticated_client(laser_mgr).get(url)
    assert unlinked.status_code == 200 and unlinked.json()["attendees"] == []
    EventInductionLink.objects.create(makerspace=space, event=event, certification_type=_certification(space, laser))
    linked = authenticated_client(laser_mgr).get(url).json()
    assert [row["user_id"] for row in linked["attendees"]] == [attendee.pk]
    # Another type's manager still reads no attendee of the laser induction.
    assert authenticated_client(lathe_mgr).get(url).json()["attendees"] == []


# Supervised session: the people picker never reaches an unrelated event's registrants -------

def test_supervised_session_binds_only_an_event_the_instructor_runs_or_an_induction():
    space, laser, _lathe, machine, laser_mgr, _ = _machines_world("scope0120-sup")
    unrelated = make_event(space)
    with pytest.raises(ValidationError):
        supervised.open_session(machine, laser_mgr, event=unrelated)
    EventInductionLink.objects.create(makerspace=space, event=unrelated, certification_type=_certification(space, laser))
    session = supervised.open_session(machine, laser_mgr, event=unrelated)
    assert session.event_id == unrelated.pk


# Incidents: triage never moves an incident out of the actor's area; ids stay in the space ----

def test_incident_triage_cannot_push_an_incident_into_another_area():
    space, laser, _lathe, machine, laser_mgr, _ = _machines_world("scope0120-inc")
    Makerspace.objects.filter(pk=space.pk).update(
        enabled_features=sorted(set(space.enabled_features) | {"safety.incidents"}))
    space.refresh_from_db()
    reporter, _ = _member(space, "scope0120-inc-reporter")
    incident = incidents.report(reporter, space, title="Spark", machine=machine)
    with pytest.raises(PermissionDenied):
        incidents.update(laser_mgr, incident, machine=None, area="lending")
    incident.refresh_from_db()
    assert incident.area == Incident.Area.MACHINES and incident.machine_id == machine.pk
    foreign_space = _space("scope0120-inc-foreign", modules=("machines",))
    foreign = Machine.objects.create(makerspace=foreign_space, machine_type=_machine_type(foreign_space), name="X")
    client = authenticated_client(reporter)
    response = client.post(f"/api/v1/member/makerspaces/{space.pk}/incidents",
                           {"title": "Probe", "machine_id": foreign.pk}, format="json")
    assert response.status_code == 404  # never a 400 confirming the id exists elsewhere


# Decision 224(b): an induction link also needs authority on the event ------------------------

@pytest.mark.skip(reason="decision 319 addendum / 329: the induction HTTP surface is retired and answers 410 certifications_retired to every call (apps/machines/retired.py)")
def test_induction_link_needs_event_authority_as_well_as_machine_authority():
    space, laser, _lathe, _machine, laser_mgr, _ = _machines_world("scope224-ind")
    event = make_event(space)
    cert = _certification(space, laser)
    url = f"/api/v1/admin/makerspaces/{space.pk}/events/{event.pk}/induction"
    refused = authenticated_client(laser_mgr).post(url, {"certification_type_id": cert.pk}, format="json")
    assert refused.status_code == 403
    assert not EventInductionLink.objects.filter(event=event).exists()
    both = staff_account(space, "scope224-ind-both", "event_manager", "machine_manager", machine_types=[laser])
    assert authenticated_client(both).post(url, {"certification_type_id": cert.pk}, format="json").status_code == 201
    only_events = staff_account(space, "scope224-ind-ev", "event_manager")
    assert authenticated_client(only_events).post(url, {"certification_type_id": cert.pk}, format="json").status_code == 403


# Decision 224(c): payee/payout money is session-only everywhere ------------------------------

def test_payout_session_helpers_hide_payout_columns_and_reports():
    from types import SimpleNamespace
    from apps.payments.payout_session import full_session, is_payout_report, strip_payout_columns
    assert full_session(SimpleNamespace())
    assert not full_session(SimpleNamespace(person_credential=object()))
    assert not full_session(SimpleNamespace(api_client=object()))
    row = {"currency": "INR", "income": 1, "payouts": 2, "money_out": 3, "net": -2, "budget_left": 5}
    assert strip_payout_columns([row]) == [{"currency": "INR", "income": 1}]
    for key in ("event-finance", "prizes-owed", "income-spending", "finance-events"):
        assert is_payout_report(REPORT_REGISTRY[key]), key
    assert not is_payout_report(REPORT_REGISTRY["most-lent"])


@pytest.mark.parametrize("kind", ["pat", "oauth"])
def test_delegated_credentials_read_no_event_payout_money(settings, kind):
    from tests.api_r2.test_person_credentials import _bearer
    from tests.events.collab_helpers import client_for
    from tests.hardware_requests.test_phase2_person_credential_boundary import delegated_credential
    from tests.payments.test_event_linked_finance_item08 import _space as finance_space
    from tests.return_helpers import make_member
    settings.API_CLIENT_AUTH_REQUIRED = False
    settings.HMAC_PROTECTED_PATH_PREFIXES = ["/api/v1/public/"]
    # 673/675: the reports module gate runs before the 403, so it is on here to reach the credential refusal.
    space = finance_space(f"scope224-pay-{kind}", modules=("events", "bookings", "reports"))
    event = open_event(space)
    manager = make_member(f"scope224-pay-{kind}-sm", space)
    base = f"/api/v1/admin/makerspace/{space.pk}/finance"
    assert client_for(manager).get(f"{base}/events/{event.pk}").status_code == 200
    assert client_for(manager).get(f"{base}/summary").status_code == 200
    api = _bearer(delegated_credential(kind, manager, space))
    assert api.get(f"{base}/events/{event.pk}").status_code == 403
    token_summary = api.get(f"{base}/summary")
    if token_summary.status_code == 200:  # when the route is delegable, payout figures are stripped
        assert all("payouts" not in row and "net" not in row for row in token_summary.json()["rows"])
    for key in ("event-finance", "prizes-owed"):
        assert api.get(f"/api/v1/admin/makerspace/{space.pk}/reports/{key}/export").status_code == 403


# Decision 224(d): handout-only roles get a counter-only API -----------------------------------

def test_handout_only_role_is_refused_inventory_wide_reports_and_exports():
    space = _reports_space("scope224-desk")
    desk = staff_account(space, "scope224-desk-h", "handover")
    stock = staff_account(space, "scope224-desk-im", "inventory_manager")
    base = f"/api/v1/admin/makerspace/{space.pk}"
    client = authenticated_client(desk)
    for path in ("reports/catalog", "analytics/loan-throughput", "reports/stock-health/export",
                 "ledger", "ledger/export", "accountability"):
        assert client.get(f"{base}/{path}").status_code in {403, 404}, path
    assert authenticated_client(stock).get(f"{base}/reports/catalog").status_code == 200
