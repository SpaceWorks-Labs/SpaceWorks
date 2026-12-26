"""A /control/ write locks and admits the space it changes: bulk delete, forms and per-object saves."""

from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.contrib import admin
from django.db import connection
from django.test import Client, RequestFactory
from django.urls import reverse
from django.utils import timezone

import config.admin_source_gate as gate_module
from apps.audit.models import AuditLog
from apps.inventory.models import Category
from apps.machines.models import Machine, MachineType
from apps.tenant_migration.models import SourceMigrationGate
from tests.accounts.control_mfa_helpers import force_control_mfa_login
from tests.r2_superadmin_local.helpers import space, superadmin

pytestmark = pytest.mark.django_db(transaction=True)


def _moving(makerspace):
    now = timezone.now()
    SourceMigrationGate.objects.create(makerspace=makerspace, state="quiesced", owner_id=uuid4(),
                                       heartbeat_at=now, lease_expires_at=now + timedelta(hours=1))


def _category(makerspace):
    return Category.objects.create(makerspace=makerspace, name="Tools", slug="tools")


def _signed_in(root):
    client = Client(HTTP_HOST="localhost")
    force_control_mfa_login(client, root)
    return client


def _bulk_delete(client, *rows):
    return client.post(reverse("admin:inventory_category_changelist"), {
        "action": "delete_selected", "_selected_action": [row.pk for row in rows], "post": "yes"})


def _receipts():
    return AuditLog.objects.filter(action="control.objects_deleted", target_type="inventory.category")


@pytest.fixture
def admitted(monkeypatch):
    """Every admission, with whether a transaction held it."""
    seen, real = [], gate_module.admit_spaces

    def record(ids):
        ids = set(ids) - {None}
        seen.append((ids, connection.in_atomic_block))
        real(ids)

    monkeypatch.setattr(gate_module, "admit_spaces", record)
    return seen


def test_a_bulk_delete_with_a_moving_space_is_refused_in_words_and_deletes_nothing():
    open_space, moving = space("bulk-open"), space("bulk-moving")
    rows = [_category(open_space), _category(moving)]
    client = _signed_in(superadmin("bulk-moving-root"))
    _moving(moving)

    response = _bulk_delete(client, *rows)

    assert response.status_code == 423
    assert response.json()["code"] == "tenant_migration_quiesced" and response.json()["detail"]
    assert Category.objects.filter(pk__in=[row.pk for row in rows]).count() == 2
    assert not _receipts().exists()


def test_a_bulk_delete_still_clears_an_archived_space_and_is_audited(admitted):
    archived = space("bulk-archived")
    row = _category(archived)
    type(archived).objects.filter(pk=archived.pk).update(archived_at=timezone.now())

    response = _bulk_delete(_signed_in(superadmin("bulk-archived-root")), row)

    assert response.status_code == 302
    assert not Category.objects.filter(pk=row.pk).exists()
    assert _receipts().count() == 1
    assert ({archived.pk}, True) in admitted


@pytest.mark.parametrize("archived", [False, True], ids=["open", "archived"])
def test_a_form_save_and_delete_admit_the_space_inside_their_transaction(admitted, archived):
    lab = space("form-space")
    row = _category(lab)
    if archived:
        type(lab).objects.filter(pk=lab.pk).update(archived_at=timezone.now())
    model_admin = admin.site._registry[Category]
    request = RequestFactory().post("/control/")
    request.user = superadmin("form-root")

    row.name = "Hand tools"
    model_admin.save_model(request, row, SimpleNamespace(changed_data=["name"]), True)
    model_admin.delete_model(request, row)

    assert admitted == [({lab.pk}, True), ({lab.pk}, True)]
    assert not Category.objects.filter(name="Hand tools").exists()


def test_a_machine_edit_that_saves_only_its_changed_fields_admits_the_space(admitted):
    lab = space("machine-space")
    kind = MachineType.objects.create(makerspace=lab, name="Lathe", slug="lathe")
    machine = Machine.objects.create(makerspace=lab, machine_type=kind, name="Old")
    request = RequestFactory().post("/control/")
    request.user = superadmin("machine-root")

    machine.name = "New"
    admin.site._registry[Machine].save_model(request, machine, SimpleNamespace(changed_data=["name"]), True)

    assert admitted == [({lab.pk}, True)]
    assert Machine.objects.get(pk=machine.pk).name == "New"
