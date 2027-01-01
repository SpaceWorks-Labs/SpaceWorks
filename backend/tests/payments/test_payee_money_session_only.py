"""Decisions 219d and 2472: payee money (event reimbursements, payouts) is read in an account session only.

A personal access token or an OAuth app connection acting as finance staff still reads the rest
of the linked finance view, but never its `reimbursements` / `payouts` sections, and every
reimbursement route refuses it with `full_session_required`.
"""

from uuid import uuid4

import pytest
from django.utils import timezone
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.events.models import EventSeries
from apps.makerspaces.platform import module_enabled
from apps.operations.views_platform_overview import PlatformOverviewExportView, PlatformOverviewView
from apps.payments.event_payouts.obligation_models import EventPayoutObligation
from tests.data_export.test_export_tokens_2458 import own_phone, staff_token
from tests.events.collab_helpers import client_for
from tests.events.ticketing_helpers import account, open_event
from tests.hardware_requests.test_phase2_person_credential_boundary import delegated_credential
from tests.api_r2.test_person_credentials import _bearer
from tests.payments.test_event_linked_finance_item08 import _charge, _space, _url
from tests.return_helpers import make_member
from tests.stage4.helpers import bearer_client

PAYEE_SECTIONS = {"reimbursements", "payouts"}


def _world(slug):
    space = _space(slug, modules=("events", "bookings", "event_reimbursements"))
    event = open_event(space)
    manager = make_member(f"{slug}-sm", space)
    _charge(space, event, 1, "10.00", "inr")
    EventPayoutObligation.objects.create(makerspace=space, event=event, event_id_snapshot=event.pk,
                                         event_title_snapshot=event.title, source_uuid=uuid4(),
                                         source_decision_revision=1, currency="INR", approved_minor=500)
    return space, event, manager


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("kind", ["pat", "oauth"])
def test_delegated_credential_never_reads_payee_money(settings, kind):
    settings.API_CLIENT_AUTH_REQUIRED = False
    settings.HMAC_PROTECTED_PATH_PREFIXES = ["/api/v1/public/"]
    space, event, manager = _world(f"payee-{kind}")

    session = client_for(manager).get(_url(space, event))
    assert session.status_code == 200, session.content
    sections = session.json()["sections"]
    assert "payouts" in sections
    assert ("reimbursements" in sections) == module_enabled(space, "event_reimbursements")

    api = _bearer(delegated_credential(kind, manager, space))
    delegated = api.get(_url(space, event))
    assert delegated.status_code == 200, delegated.content
    visible = set(delegated.json()["sections"])
    assert "registration_charges" in visible
    assert not PAYEE_SECTIONS & visible

    for route in ("programme", "requests", "claims"):
        path = f"/api/v1/admin/events/{event.pk}/reimbursements/{route}/"
        if route != "programme" and module_enabled(space, "event_reimbursements"):
            assert client_for(manager).get(path).status_code == 200, (route, "session")
        denied = api.get(path)
        assert denied.status_code == 403, (route, denied.content)


@pytest.mark.django_db(transaction=True)
def test_the_staff_members_own_phone_reads_the_reimbursements_on_both_pages():
    """Decision 2472: claims are handled on the phone too, so the event's linked finance shows them there as well. The
    payouts and the budget, which includes them, stay with the browser, like their own pages."""
    space, event, manager = _world("payee-phone")
    bearer_client(manager)  # two-step sign-in, which a staff phone needs
    phone = own_phone(manager, space)
    claims = phone.get(f"/api/v1/admin/events/{event.pk}/reimbursements/requests/")
    sections = phone.get(_url(space, event)).json()["sections"]
    assert (claims.status_code, "reimbursements" in sections) == (200, True), claims.content
    assert not {"payouts", "budget"} & set(sections)
    assert phone.get(f"/api/v1/admin/makerspace/{space.pk}/finance/events/{event.pk}").status_code == 403


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("session", ["browser", "phone", "pat", "oauth"])
def test_the_money_card_of_a_series_opens_in_the_browser_only(session, monkeypatch):
    space, event, manager = _world(f"payee-series-{session}")
    now = timezone.now()
    series = EventSeries.objects.create(
        makerspace=space, title="Weekly workshops", recurrence_timezone="UTC", dtstart_local_date=now.date(),
        dtstart_local_time=now.time().replace(microsecond=0), recurrence_rule="FREQ=WEEKLY;COUNT=2", duration_minutes=120)
    event.series, event.series_revision, event.series_occurrence_key = series, 1, "first"
    event.save(update_fields=["series", "series_revision", "series_occurrence_key"])
    browser = bearer_client(manager)
    client = {"browser": lambda: browser, "phone": lambda: own_phone(manager, space)}.get(
        session, lambda: staff_token(session, manager, space, monkeypatch))()
    answer = client.get(f"/api/v1/admin/event-series/{series.pk}/")
    assert answer.status_code == 200, answer.content
    assert (answer.json()["money"] is not None) == (session == "browser")


@pytest.mark.django_db
@pytest.mark.parametrize("view", [PlatformOverviewView, PlatformOverviewExportView])
@pytest.mark.parametrize("credential", ["person_credential", "api_client"])
def test_the_platform_totals_open_in_the_browser_only(view, credential):
    admin = account("payee-platform-admin")
    admin.role = "superadmin"
    admin.save(update_fields=["role"])
    request = APIRequestFactory().get("/")
    force_authenticate(request, admin)
    setattr(request, credential, object())
    answer = view.as_view()(request)
    assert (answer.status_code, answer.data["code"]) == (403, "full_session_required")
