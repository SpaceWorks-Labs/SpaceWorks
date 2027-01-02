"""FLOW-MEMBER (decision 1139): inbox rows edited in each state (visible, snoozed, archived), roles and tenancy.

Read, snooze, archive and restore are the person's own state on their own row; a foreign row, a foreign
space and an anonymous caller are refused, and switching `notifications.inbox_snooze` off keeps the columns.
"""
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.notifications.models_inbox import NotificationInboxRow
from tests.fixed_roles.helpers import staff_account
from tests.notifications.test_inbox_conditions_246 import _row, _space, _url
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db
SNOOZE = "notifications.inbox_snooze"


def _world(slug, snooze=True):
    space = _space(slug)
    if snooze:
        space.enabled_features = sorted({*space.enabled_features, SNOOZE})
        space.save(update_fields=["enabled_features"])
    me = staff_account(space, f"{slug}-me", "space_manager")
    return space, me, authenticated_client(me)


def _ids(client, space, **params):
    return [row["id"] for row in client.get(_url(space), params).json()["results"]]


def test_snooze_hides_until_the_time_then_restore_brings_it_back_and_each_step_is_audited():
    space, me, client = _world("fm-inbox-snooze")
    row = _row(space, me)
    until = (timezone.now() + timedelta(days=2)).isoformat()
    done = client.post(_url(space, f"/{row.pk}/snooze"), {"until": until}, format="json")
    assert done.status_code == 200
    assert _ids(client, space) == [] and client.get(_url(space, "/unread-count")).json()["count"] == 0
    row.refresh_from_db()
    row.snoozed_until = timezone.now() - timedelta(minutes=1)  # the time passes
    row.save(update_fields=["snoozed_until"])
    assert _ids(client, space) == [row.pk]
    assert client.post(_url(space, f"/{row.pk}/snooze"), {"until": until}, format="json").status_code == 200
    assert client.post(_url(space, f"/{row.pk}/restore"), format="json").status_code == 200
    assert _ids(client, space) == [row.pk]
    assert AuditLog.objects.filter(makerspace=space, action="notification.inbox_snoozed").count() == 2
    assert AuditLog.objects.filter(makerspace=space, action="notification.inbox_restored").count() == 1


@pytest.mark.parametrize("until_delta", [timedelta(days=-1), timedelta(days=31)])
def test_snooze_outside_the_next_30_days_is_400_and_changes_nothing(until_delta):
    space, me, client = _world("fm-inbox-bounds")
    row = _row(space, me)
    until = (timezone.now() + until_delta).isoformat()
    assert client.post(_url(space, f"/{row.pk}/snooze"), {"until": until}, format="json").status_code == 400
    row.refresh_from_db()
    assert row.snoozed_until is None


def test_archive_is_listed_only_under_archived_and_restore_clears_it():
    space, me, client = _world("fm-inbox-archive")
    row = _row(space, me)
    assert client.post(_url(space, f"/{row.pk}/archive"), format="json").status_code == 200
    assert _ids(client, space) == [] and _ids(client, space, archived="true") == [row.pk]
    assert client.post(_url(space, f"/{row.pk}/archive"), format="json").status_code == 200  # repeat is harmless
    assert client.post(_url(space, f"/{row.pk}/restore"), format="json").status_code == 200
    row.refresh_from_db()
    assert row.archived_on is None and row.snoozed_until is None and _ids(client, space) == [row.pk]


def test_read_is_idempotent_and_keeps_the_first_read_stamp():
    space, me, client = _world("fm-inbox-read")
    row = _row(space, me)
    assert client.post(_url(space, f"/{row.pk}/read"), format="json").status_code == 200
    row.refresh_from_db()
    first = row.read_at
    assert first is not None
    assert client.post(_url(space, f"/{row.pk}/read"), format="json").status_code == 200
    row.refresh_from_db()
    assert row.read_at == first
    assert AuditLog.objects.filter(makerspace=space, action="notification.inbox_read").count() == 1


def test_switch_off_refuses_snooze_archive_restore_with_typed_404_and_keeps_stored_state():
    space, me, client = _world("fm-inbox-off")
    row = _row(space, me)
    assert client.post(_url(space, f"/{row.pk}/archive"), format="json").status_code == 200
    space.enabled_features = sorted(set(space.enabled_features) - {SNOOZE})
    space.save(update_fields=["enabled_features"])
    for tail, body in (("/snooze", {"until": (timezone.now() + timedelta(days=1)).isoformat()}),
                       ("/archive", None), ("/restore", None)):
        refused = client.post(_url(space, f"/{row.pk}{tail}"), body, format="json")
        assert refused.status_code == 404 and refused.json()["code"] == "feature_disabled"
    row.refresh_from_db()
    assert row.archived_on is not None  # no data loss
    assert _ids(client, space) == [row.pk]  # with the switch off every row shows again


def test_foreign_row_foreign_space_and_anonymous_are_refused_and_change_nothing():
    space, me, client = _world("fm-inbox-tenancy")
    other = staff_account(space, "fm-inbox-other", "space_manager")
    theirs = _row(space, other, "theirs")
    for tail, body in (("/read", None), ("/archive", None), ("/restore", None),
                       ("/snooze", {"until": (timezone.now() + timedelta(days=1)).isoformat()})):
        assert client.post(_url(space, f"/{theirs.pk}{tail}"), body, format="json").status_code == 404
        assert APIClient().post(_url(space, f"/{theirs.pk}{tail}"), body, format="json").status_code in (401, 403)
    theirs.refresh_from_db()
    assert theirs.read_at is None and theirs.archived_on is None and theirs.snoozed_until is None
    elsewhere, _me2, _c2 = _world("fm-inbox-elsewhere")
    mine = _row(space, me)
    assert client.post(_url(elsewhere, f"/{mine.pk}/read"), format="json").status_code in (403, 404)
    assert NotificationInboxRow.objects.get(pk=mine.pk).read_at is None


def _put_in_state(row, state):
    if state == "snoozed":
        row.snoozed_until = timezone.now() + timedelta(days=3)
    elif state == "archived":
        row.archived_on = timezone.now()
    row.save(update_fields=["snoozed_until", "archived_on"])


@pytest.mark.parametrize("op", ["read", "snooze", "archive", "restore"])
@pytest.mark.parametrize("state", ["visible", "snoozed", "archived"])
def test_every_row_action_from_every_row_state_lands_in_the_decided_state(state, op):
    space, me, client = _world(f"fm-inbox-{op}-{state}")
    row = _row(space, me)
    _put_in_state(row, state)
    until = timezone.now() + timedelta(days=5)
    body = {"until": until.isoformat()} if op == "snooze" else None
    assert client.post(_url(space, f"/{row.pk}/{op}"), body, format="json").status_code == 200
    row.refresh_from_db()
    if op == "read":
        assert row.read_at is not None and (row.snoozed_until is None) == (state != "snoozed")
        assert (row.archived_on is not None) == (state == "archived")  # reading never un-hides
    elif op == "snooze":
        assert row.snoozed_until is not None and abs((row.snoozed_until - until).total_seconds()) < 1
        assert (row.archived_on is not None) == (state == "archived")
    elif op == "archive":
        assert row.archived_on is not None
    else:
        assert row.archived_on is None and row.snoozed_until is None
