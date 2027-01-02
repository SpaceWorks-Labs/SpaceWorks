"""/control/ repairs paused and archived spaces; a moving space is refused 423; a closed one with a message."""

from datetime import timedelta
from uuid import uuid4

import pytest
from django.contrib import admin
from django.contrib.messages import get_messages
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.inventory.models import Category
from apps.makerspaces import servability
from apps.space_controls import superadmin_bypass
from apps.tenant_migration.middleware import SourceMigrationGateMiddleware
from apps.tenant_migration.models import SourceMigrationGate
from tests.accounts.control_mfa_helpers import force_control_mfa_login
from tests.r2_superadmin_local.helpers import space, superadmin

pytestmark = pytest.mark.django_db(transaction=True)

REPAIRABLE = ["paused", "archived", "archived_and_paused"]
CLOSED = ["importing", "aborted", "migrated_out"]
OPERATIONS = ["save", "delete", "bulk_delete"]


def _put_in(makerspace, state):
    changes = {}
    if state in ("archived", "archived_and_paused"):
        changes["archived_at"] = timezone.now()
    if state in ("paused", "archived_and_paused"):
        changes["lifecycle_state"] = "suspended"
    if state in ("importing", "aborted"):
        changes["lifecycle_state"] = state
    if changes:
        type(makerspace).objects.filter(pk=makerspace.pk).update(**changes)
    if state in ("quiesced", "migrated_out"):
        now = timezone.now()
        SourceMigrationGate.objects.create(makerspace=makerspace, state=state, owner_id=uuid4(),
                                           heartbeat_at=now, lease_expires_at=now + timedelta(hours=1))


def _powers():
    return servability.superadmin_admitted(), superadmin_bypass._state.get()


def _next_request_is_plain(monkeypatch):
    """The request right after, in the same worker, starts and ends without a superadmin's powers."""
    assert _powers() == (False, None)
    seen, real = [], SourceMigrationGateMiddleware._dispatch

    def record(self, request, match, ids):
        seen.append(_powers())
        return real(self, request, match, ids)

    monkeypatch.setattr(SourceMigrationGateMiddleware, "_dispatch", record)
    response = Client(HTTP_HOST="localhost").post(reverse("notifications:one-click-unsubscribe", args=["no-token"]))
    assert response.status_code == 400
    assert seen == [(False, None)] and _powers() == (False, None)


def _post(state, operation, **client_options):
    lab = space("repair-space")
    row = Category.objects.create(makerspace=lab, name="Tools", slug="tools")
    client = Client(HTTP_HOST="localhost", **client_options)
    force_control_mfa_login(client, superadmin("repair-root"))
    _put_in(lab, state)
    if operation == "save":
        response = client.post(reverse("admin:inventory_category_change", args=[row.pk]),
                               {"name": "Hand tools", "slug": "tools", "display_order": "0"})
    elif operation == "delete":
        response = client.post(reverse("admin:inventory_category_delete", args=[row.pk]), {"post": "yes"})
    else:
        response = client.post(reverse("admin:inventory_category_changelist"),
                               {"action": "delete_selected", "_selected_action": [row.pk], "post": "yes"})
    return row, response


def _written(row, operation):
    current = Category.objects.filter(pk=row.pk).first()
    return current.name == "Hand tools" if operation == "save" else current is None


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("state", REPAIRABLE)
def test_a_paused_or_archived_space_can_be_repaired(monkeypatch, state, operation):
    row, response = _post(state, operation)
    assert response.status_code == 302
    assert any("success" in str(m).lower() for m in get_messages(response.wsgi_request))
    assert _written(row, operation)
    _next_request_is_plain(monkeypatch)


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("state", CLOSED)
def test_a_closed_space_answers_with_a_message_and_nothing_is_written(monkeypatch, state, operation):
    row, response = _post(state, operation)
    assert response.status_code == 302
    assert [str(m) for m in get_messages(response.wsgi_request)] == [
        "This space is closed for changes, so nothing was saved."]
    assert not _written(row, operation)
    _next_request_is_plain(monkeypatch)


@pytest.mark.parametrize("operation", OPERATIONS)
def test_a_moving_space_stays_423(monkeypatch, operation):
    row, response = _post("quiesced", operation)
    assert response.status_code == 423
    assert response.json()["detail"] == "This makerspace is temporarily frozen for tenant migration."
    assert not _written(row, operation)
    _next_request_is_plain(monkeypatch)


def test_a_save_that_raises_leaves_no_superadmin_behind(monkeypatch):
    def fail(*args):
        assert servability.superadmin_admitted()
        raise RuntimeError("save failed")

    monkeypatch.setattr(admin.site._registry[Category], "save_model", fail)
    row, response = _post("paused", "save", raise_request_exception=False)
    assert response.status_code == 500
    assert not _written(row, "save")
    _next_request_is_plain(monkeypatch)
