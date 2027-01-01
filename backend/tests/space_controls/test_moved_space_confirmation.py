"""backend-B07-r8 F1: the server itself asks before it deletes, or plans to delete, a space that moved to another server.

A dialog that was opened before the move, and a direct API call, say nothing about the move. The last test needs PostgreSQL.
"""
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace as NS

import pytest
from django.contrib import admin
from django.template.loader import render_to_string
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.makerspaces import admin_lifecycle_actions, lifecycle, lifecycle_purge
from apps.makerspaces.models import Makerspace
from apps.space_controls import schedule_mail, services_schedule, views_controls, views_lifecycle
from apps.space_controls.errors import SpaceControlConflict
from apps.space_controls.serializers import SpacePurgeRequestSerializer, SpaceScheduleRequestSerializer
from apps.tenant_migration import moved_out_notice

MOVED = datetime(2026, 12, 1, tzinfo=UTC)
TOLD = {"server": "server-new", "fingerprint": "abc123", "moved_at": MOVED}
WIRE = {**TOLD, "moved_at": MOVED.isoformat()}


def space(**extra):
    row = Makerspace(pk=7, name="Lab", slug="lab", archived_at=MOVED)
    for name, value in extra.items():
        setattr(row, name, value)
    return row


@pytest.fixture(autouse=True)
def no_hosting_money(monkeypatch):
    """These spaces are owed nothing by the platform (decision 2431 is tested with the hosting refunds)."""
    monkeypatch.setattr("apps.managed_hosting.purge_hold.hold_lines", lambda space: [])


@pytest.fixture
def went(monkeypatch):
    def put(told):
        monkeypatch.setattr(moved_out_notice, "moved_out", lambda row: told)
    put(TOLD)
    return put


@pytest.fixture
def plan(monkeypatch):
    """`schedule` on an archived space, without a database."""
    state = NS(has_schedule=False, saved=0)
    state.save = lambda: setattr(state, "saved", state.saved + 1)
    monkeypatch.setattr(services_schedule, "require_platform_superadmin", lambda actor: None)
    monkeypatch.setattr(services_schedule, "transaction", NS(atomic=nullcontext))
    monkeypatch.setattr(services_schedule, "locked_space", lambda pk, **_more: space())
    monkeypatch.setattr(services_schedule, "locked_state", lambda row: state)
    monkeypatch.setattr(services_schedule.audit, "record", lambda *a, **k: None)
    monkeypatch.setattr(schedule_mail, "schedule_set_mail", lambda row, kept: None)
    monkeypatch.setattr(views_controls.Makerspace, "objects", NS(get=lambda pk: space()))

    def run(**body):
        data = SpaceScheduleRequestSerializer(data={"confirm_slug": "lab", **body})
        data.is_valid(raise_exception=True)
        views_controls.ScheduleView().run(User(pk=1), 7, data.validated_data)
        return state
    return run, state


def test_a_schedule_for_a_moved_space_needs_the_confirmation(went, plan):
    run, state = plan
    for body in ({}, {"confirm_moved": False}):
        with pytest.raises(SpaceControlConflict) as refusal:
            run(**body)
        told = refusal.value.detail
        assert (refusal.value.status_code, told["code"], told["moved_out"]) == (409, "space_moved_unconfirmed", WIRE)
        assert "server-new" in told["detail"]
    assert state.saved == 0
    assert run(confirm_moved=True).purge_due_at is not None
    assert state.saved == 1


def test_a_space_that_never_moved_is_scheduled_as_before(went, plan):
    went(None)
    assert plan[0]().saved == 1


class Admitted(Exception):
    pass


@pytest.fixture
def body(monkeypatch):
    """The deletion body up to its write admission."""
    def admit(*_args):
        raise Admitted
    monkeypatch.setattr(lifecycle_purge, "connection", NS(cursor=lambda: nullcontext(NS(execute=lambda *a: None))))
    monkeypatch.setattr(lifecycle_purge, "require_current_platform_superadmin", lambda actor, lock=False: actor)
    monkeypatch.setattr("apps.card_designs.org_default_home.rehome_before_purge", lambda *a: None)
    monkeypatch.setattr("apps.makerspaces.lifecycle_purge_money.require_money_settled", lambda row: None)
    monkeypatch.setattr("apps.managed_hosting.purge_hold.require_returned", lambda *a: None)
    monkeypatch.setattr(lifecycle_purge, "archived_write_authority", admit)
    monkeypatch.setattr(lifecycle_purge, "require_platform_superadmin", lambda actor: None)
    monkeypatch.setattr(lifecycle_purge, "tenant_purge_scope", lambda pk: nullcontext((space(), None)))
    monkeypatch.setattr(lifecycle, "purge", lifecycle_purge.purge.__wrapped__)
    monkeypatch.setattr(views_lifecycle.Makerspace, "objects", NS(get=lambda pk: space()))

    def run(**sent):
        data = SpacePurgeRequestSerializer(data={"confirm_slug": "lab", **sent})
        data.is_valid(raise_exception=True)
        views_lifecycle.PurgeView().run(User(pk=1), 7, data.validated_data)
    return run


def test_a_purge_at_once_follows_the_same_rule(went, body):
    with pytest.raises(SpaceControlConflict) as refusal:
        body()
    assert (refusal.value.detail["code"], refusal.value.detail["moved_out"]) == ("space_moved_unconfirmed", WIRE)
    with pytest.raises(Admitted):
        body(confirm_moved=True)
    went(None)
    with pytest.raises(Admitted):
        body()


@pytest.mark.parametrize("told, reminded", [(TOLD, False), (None, True)])
def test_no_reminder_for_a_schedule_the_move_ended(told, reminded, went, monkeypatch):
    went(told)
    now = MOVED + timedelta(days=5)
    state = NS(pk=3, archive_on=None, purge_due_at=now + timedelta(days=5), has_schedule=True, reminders_sent=[],
               scheduled_at=MOVED - timedelta(days=9), makerspace=space(), save=lambda **k: None)
    mails, cleared = [], []
    monkeypatch.setattr("django.db.transaction.atomic", nullcontext)
    monkeypatch.setattr(services_schedule, "_locked_pair", lambda pk, **_more: (state.makerspace, state))
    monkeypatch.setattr(services_schedule, "_clear", cleared.append)
    monkeypatch.setattr(services_schedule.audit, "record", lambda *a, **k: None)
    monkeypatch.setattr(schedule_mail, "schedule_manager_mail", lambda *a, **k: mails.append(k["event"]))
    assert schedule_mail.send_reminder(state, now) is reminded
    assert mails == (["space_control_purge_reminder"] if reminded else [])
    assert cleared == ([] if reminded else [state])


@pytest.fixture
def control(monkeypatch):
    """The /control/ page of spaces with its messages and purges collected."""
    page = admin.site._registry[Makerspace]
    said, purged = [], []
    monkeypatch.setattr(page, "message_user", lambda request, text, level=None: said.append(str(text)))
    monkeypatch.setattr(lifecycle, "purge", lambda row, actor, *, confirm_moved=False: purged.append(confirm_moved))
    return page, said, purged


@pytest.mark.parametrize("ticked", [False, True])
def test_the_control_purge_action_passes_the_ticked_box_on(ticked, control):
    page, _said, purged = control
    sent = {"confirm_purge": "1", "slug_7": "lab", **({"moved_7": "1"} if ticked else {})}
    page.purge_makerspaces(NS(POST=sent, user=User(pk=1)), NS(order_by=lambda name: [space()]))
    assert purged == [ticked]


@pytest.mark.parametrize("moved", [False, True])
def test_the_control_confirmation_page_has_the_box_only_for_a_moved_space(moved, went, monkeypatch):
    went(TOLD if moved else None)
    monkeypatch.setattr("apps.tenant_migration.aborted_import_purge.notice_lines", lambda row: [])
    monkeypatch.setattr("apps.backup.offsite_retention.copies_out_of_reach", lambda row: [])
    monkeypatch.setattr(lifecycle, "archive_impact", lambda row: {})
    page = render_to_string("admin/makerspaces/purge_confirmation.html",
                            {"impacts": admin_lifecycle_actions.visible_archive_impacts([space()])})
    assert ('name="moved_7"' in page) is moved


def test_the_plain_control_delete_page_sends_a_moved_space_to_the_purge_action(went, control, monkeypatch):
    page, said, purged = control
    monkeypatch.setattr(page, "get_object", lambda request, pk: space())
    monkeypatch.setattr(page, "has_delete_permission", lambda request, row=None: True)
    answer = admin_lifecycle_actions.MakerspaceLifecycleActionsMixin.delete_view(page, NS(method="POST", POST={"post": "yes"}), "7")
    assert answer.status_code == 302 and purged == []
    assert "server-new" in said[0] and "Nothing was deleted" in said[0]


@pytest.mark.django_db
def test_the_routes_ask_first_and_then_do_it(went):
    from tests.accounts.reauth_helpers import force_recent_authenticate
    from tests.governance.test_gov_lifecycle import platform
    from tests.return_helpers import make_space
    row = make_space("moved-asks-first")
    actor, client = platform(), APIClient()
    force_recent_authenticate(client, actor)
    lifecycle.archive(row, actor)
    url, sent = f"/api/v1/admin/platform/spaces/{row.pk}", {"confirm_slug": row.slug}
    for path in ("schedule", "purge"):
        refused = client.post(f"{url}/{path}", sent, format="json")
        assert (refused.status_code, refused.json()["code"]) == (409, "space_moved_unconfirmed"), path
        assert refused.json()["moved_out"]["server"] == "server-new"
    assert client.post(f"{url}/schedule", {**sent, "confirm_moved": True}, format="json").status_code == 200
    assert client.post(f"{url}/purge", {**sent, "confirm_moved": True}, format="json").status_code == 204
    assert not Makerspace.objects.filter(pk=row.pk).exists()
