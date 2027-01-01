"""Decisions 2252 and 2375: what staff limited to one unit may change and read in four whole-space places.

An organization's free hours, shelf checks, archive requests and the messaging settings. The cases marked `django_db`
need PostgreSQL; the others do not.
"""
from datetime import datetime, timezone as dt_timezone
from types import SimpleNamespace as NS

import pytest

from apps.accounts.models import User
from apps.admin_api.views_archive_requests import MakerspaceArchiveRequestSerializer
from apps.bookings import views_organization_hours as hours
from apps.bookings.models_organization_hours import OrganizationHoursAllowance, OrganizationHoursLedger
from apps.devices import views_shelf
from apps.devices.models import ShelfCheck
from apps.integrations.messaging import views_settings
from apps.makerspaces import colleague_names
from apps.makerspaces.models import MakerspaceArchiveRequest
from tests.admin_api.unit_scope_3_support import (  # noqa: F401
    A, ACTOR, SPACE, forbids, limits, refused, three,
)

NEAR, FAR = 4, 9
PEOPLE = (ACTOR.pk, NEAR, FAR)
HIDDEN = "A colleague"
NOW = datetime(2026, 12, 26, tzinfo=dt_timezone.utc)


@pytest.fixture
def unit(limits, monkeypatch):  # noqa: F811
    limits.asked = []

    def visible(actor, space_id, action):
        limits.asked.append(action)
        return {NEAR} if action in limits.narrow else None
    monkeypatch.setattr(colleague_names, "visible_user_ids", visible)
    return limits


def _user(pk):
    return User(pk=pk, username=f"user{pk}")


@pytest.mark.parametrize("view, method, write", [(hours.OrganizationHoursBankView, "patch", "update_allowance"),
                                                 (hours.OrganizationHoursLedgerView, "post", "adjust")])
def test_a_change_of_the_hours_asks_for_the_whole_space_before_the_body(view, method, write, limits, monkeypatch):  # noqa: F811
    monkeypatch.setattr(hours, "staff_target", lambda *a: (SPACE, NS(pk=5)))
    monkeypatch.setattr(hours.service, write, lambda *a, **k: pytest.fail("a limited role changed the hours"))
    call = getattr(view(), method)
    limits.narrow = {A.MANAGE_BOOKINGS, A.MANAGE_MEMBERS}
    assert refused(call, NS(user=ACTOR), 7, 5)  # a request without a body: reading it would raise AttributeError
    limits.narrow = {A.MANAGE_MEMBERS}  # one of the two for the whole space is enough
    with pytest.raises(AttributeError):
        call(NS(user=ACTOR), 7, 5)


def test_the_hours_ledger_names_only_known_colleagues(unit, monkeypatch):
    rows = [OrganizationHoursLedger(pk=pk, entry="grant", minutes=60, reason="x", actor=_user(pk), created_at=NOW)
            for pk in PEOPLE]
    monkeypatch.setattr(hours, "staff_target", lambda *a: (SPACE, NS(pk=5)))
    monkeypatch.setattr(hours.service, "ledger_rows", lambda *a: rows)
    monkeypatch.setattr(hours.PageNumberPagination, "paginate_queryset", lambda self, found, request: found)
    monkeypatch.setattr(hours.PageNumberPagination, "get_paginated_response", lambda self, data: {"rows": data})

    def names():
        return [row["actor_name"] for row in hours.OrganizationHoursLedgerView().get(NS(user=ACTOR), 7, 5)["rows"]]
    assert names() == ["user3", "user4", "user9"]
    unit.narrow = {A.MANAGE_BOOKINGS}
    unit.asked.clear()
    assert names() == ["user3", "user4", HIDDEN]
    assert unit.asked == [A.MANAGE_BOOKINGS]  # once a page


def test_shelf_checks_name_only_known_colleagues(unit, monkeypatch):
    rows = [ShelfCheck(makerspace_id=7, checked_by=_user(pk), created_at=NOW, entries=[]) for pk in PEOPLE]
    monkeypatch.setattr(views_shelf.checks, "history", lambda *a: rows)
    monkeypatch.setattr(views_shelf.checks, "detail", lambda actor, pk: rows[pk])
    monkeypatch.setattr(views_shelf.StaffListPagination, "paginate_queryset", lambda self, found, request: found)
    monkeypatch.setattr(views_shelf.StaffListPagination, "get_paginated_response", lambda self, data: data)
    request = NS(user=ACTOR)

    def names():
        listed = [row["checked_by_name"] for row in views_shelf.ShelfCheckListView().get(request, 7)]
        assert [views_shelf.ShelfCheckDetailView().get(request, at).data["checked_by_name"] for at in range(3)] == listed
        return listed
    assert names() == ["user3", "user4", "user9"]
    unit.narrow = {A.EDIT_INVENTORY}
    assert names() == ["user3", "user4", HIDDEN]
    unit.asked.clear()
    views_shelf.ShelfCheckListView().get(request, 7)
    assert unit.asked == [A.EDIT_INVENTORY]


def test_archive_requests_give_no_name_and_no_id_of_an_unknown_person(unit):
    rows = [MakerspaceArchiveRequest(pk=1, makerspace_id=7, requested_by=_user(FAR), resolved_by=_user(ACTOR.pk)),
            MakerspaceArchiveRequest(pk=2, makerspace_id=7, requested_by=_user(NEAR), resolved_by=_user(FAR)),
            MakerspaceArchiveRequest(pk=3, makerspace_id=7, requested_by=_user(NEAR))]

    def people():
        data = MakerspaceArchiveRequestSerializer(rows, many=True, context={"request": NS(user=ACTOR)}).data
        return [(row["requested_by"], row["requested_by_username"], row["resolved_by"], row["resolved_by_username"])
                for row in data]
    assert people() == [(FAR, "user9", 3, "user3"), (NEAR, "user4", FAR, "user9"), (NEAR, "user4", None, None)]
    unit.narrow = {A.MANAGE_MAKERSPACE}
    unit.asked.clear()
    assert people() == [(None, HIDDEN, 3, "user3"), (NEAR, "user4", None, HIDDEN), (NEAR, "user4", None, None)]
    assert unit.asked == [A.MANAGE_MAKERSPACE]


def test_the_webhook_token_is_empty_for_limited_staff(limits, monkeypatch):  # noqa: F811
    monkeypatch.setattr(views_settings, "settings_space", lambda *a: SPACE)
    monkeypatch.setattr(views_settings, "settings_payload", lambda space: {"whatsapp_webhook_verify_token": "tok"})
    monkeypatch.setattr(views_settings, "MessagingSettingsSerializer", lambda data, **_more: NS(data=data))

    def token():
        return views_settings.MessagingSettingsView().get(NS(user=ACTOR), 7).data["whatsapp_webhook_verify_token"]
    assert token() == "tok"
    limits.narrow = {A.MANAGE_MAKERSPACE}
    assert token() == ""


@pytest.mark.django_db(transaction=True)
def test_a_limited_lead_reads_the_hours_of_an_organization_and_changes_nothing():
    from apps.audit.models import AuditLog
    from apps.organizations.models import Organization, OrganizationMakerspace
    world, lead, boss, unlimit = three("shared-hours", "bookings.organization_bookings", modules=("bookings",))
    organization = Organization.objects.create(name="Partner", slug="shared-hours-org")
    OrganizationMakerspace.objects.create(organization=organization, makerspace=world.space, relationship="affiliate")
    bank = f"/api/v1/admin/makerspace/{world.space.pk}/organizations/{organization.pk}/hours-bank/"
    allowance, grant = {"allowance_minutes": 600}, {"entry": "grant", "minutes": 60, "reason": "Sponsor"}
    assert boss.patch(bank, allowance, format="json").status_code == 200
    assert boss.post(bank + "ledger/", grant, format="json").status_code == 201
    entries = AuditLog.objects.filter(action__startswith="organization.hours_").count()

    assert forbids(lead.patch(bank, {"allowance_minutes": 6000}, format="json"))
    assert forbids(lead.post(bank + "ledger/", grant, format="json"))
    assert OrganizationHoursAllowance.objects.get(organization=organization).allowance_minutes == 600
    assert OrganizationHoursLedger.objects.filter(organization=organization).count() == 1
    assert AuditLog.objects.filter(action__startswith="organization.hours_").count() == entries
    assert lead.get(bank).json()["allowance_minutes"] == 600
    assert lead.get(bank + "ledger/").json()["results"][0]["actor_name"] == HIDDEN
    assert boss.get(bank + "ledger/").json()["results"][0]["actor_name"] != HIDDEN
    unlimit()
    assert lead.patch(bank, {"allowance_minutes": 660}, format="json").status_code == 200


@pytest.mark.django_db(transaction=True)
def test_a_limited_lead_reads_archive_requests_and_messaging_settings_without_names_or_token():
    from apps.integrations.models_messaging_settings import MakerspaceMessagingSettings
    world, lead, boss, _unlimit = three("shared-lists", modules=("whatsapp",))
    MakerspaceArchiveRequest.objects.create(makerspace=world.space, requested_by=world.boss, reason="Closing")
    MakerspaceMessagingSettings.objects.create(makerspace=world.space, whatsapp_webhook_verify_token="tok")
    requests = world.url("admin-makerspace-archive-requests")
    settings = f"/api/v1/admin/makerspace/{world.space.pk}/messaging-settings"
    answers = {client: (client.get(requests), client.get(settings)) for client in (lead, boss)}
    assert {answer.status_code for pair in answers.values() for answer in pair} == {200}
    (listed, _), (known, _) = ((pair[0].json(), pair[1]) for pair in answers.values())
    assert (listed[0]["requested_by"], listed[0]["requested_by_username"]) == (None, HIDDEN)
    assert (known[0]["requested_by"], known[0]["requested_by_username"]) == (world.boss.pk, world.boss.username)
    assert [pair[1].json()["whatsapp_webhook_verify_token"] for pair in answers.values()] == ["", "tok"]
