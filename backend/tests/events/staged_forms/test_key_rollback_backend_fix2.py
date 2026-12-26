"""Backend R2 finding 1: provisioning shares the staged command's rollback."""
from contextlib import contextmanager
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from django.db import connection, transaction
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.core.lock_order import makerspace_write_boundary
from apps.audit.models import AuditLog
from apps.encryption import tenant_preparation
from apps.encryption.account_models import PiiAccountWriteFence
from apps.encryption.crypto import PiiKeyUnavailable
from apps.encryption.models import MakerspaceEncryptionKey
from apps.encryption.write_fence import PiiWriteFenced
from apps.events.models import EventCommandReceipt, EventFormRevision
from apps.events.staged_forms import stage_workflow, transactions
from apps.events.staged_forms.definition_models import EventStageForm
from apps.events.staged_forms.response_models import StageFormAssignment, StageFormResponse
from apps.events.staged_forms.views_admin import StageDefinitionDetailView
from tests.modules.test_switch_matrix_objects_ev_support import no_writes
from .conftest import definition

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def snapshot():
    return {model._meta.label: list(model.objects.order_by("pk").values()) for model in (
        MakerspaceEncryptionKey, AuditLog, EventCommandReceipt, EventStageForm,
        EventFormRevision, StageFormAssignment, StageFormResponse)}


def setup(env, settings):
    row = definition(env, reminder_offsets=[])
    settings.PII_KEY_BROKER = "local"
    settings.PII_MASTER_KEY = Fernet.generate_key().decode()
    settings.PII_ENCRYPTION_ENABLED = True
    assert MakerspaceEncryptionKey.objects.filter(makerspace=env.space).count() == 0
    return row, {"operation_id": str(uuid4()), "expected_version": row.version,
                 "settings": {"title": "Updated checklist"}}


def send(env, row, data):
    request = APIRequestFactory().patch("/stage/", data, format="json",
        HTTP_IDEMPOTENCY_KEY=data["operation_id"])
    force_authenticate(request, user=env.manager)
    return StageDefinitionDetailView.as_view()(request, pk=env.event.pk, stage_form_id=row.pk)


def assert_success_once(env, row, data):
    response = send(env, row, data)
    assert (response.status_code, response.data.get("code")) == (200, None)
    row.refresh_from_db()
    # A published form keeps its title until the next Publish; the new one waits as the draft.
    assert (row.title, row.draft_settings, row.version) == (
        "checklist", {"title": "Updated checklist"}, data["expected_version"] + 1)
    assert MakerspaceEncryptionKey.objects.filter(makerspace=env.space, status="active").count() == 1
    assert AuditLog.objects.filter(makerspace=env.space, action="encryption.dek_created").count() == 1
    assert AuditLog.objects.filter(makerspace=env.space, action="event.stage_form.configured").count() == 1
    assert EventCommandReceipt.objects.filter(event=env.event).count() == 1
    before = snapshot()
    with no_writes():
        replay = send(env, row, data)
    assert (replay.status_code, replay.data.get("code"), replay.data) == (200, None, response.data)
    assert snapshot() == before
    assert not tenant_preparation.holds_tenant_key(env.space.pk)


def test_stale_stage_request_keeps_key_audit_domain_and_receipts_unchanged(stage_env, settings):
    env = stage_env
    row, data = setup(env, settings)
    before = snapshot()
    response = send(env, row, {**data, "expected_version": row.version + 1})
    assert (response.status_code, response.data["code"]) == (409, "stale_version")
    assert snapshot() == before
    assert_success_once(env, row, data)


def test_locked_module_refusal_attempts_no_write_then_retry_succeeds(stage_env, settings, monkeypatch):
    env = stage_env
    row, data = setup(env, settings)
    original = transactions.prepared_keys
    before = snapshot()

    @contextmanager
    def disable_after_preparation(*args, **kwargs):
        with original(*args, **kwargs) as publish:
            env.space.enabled_modules.remove("events")
            with makerspace_write_boundary((env.space.pk,), role="write", pii_tenants=()):
                env.space.save(update_fields=["enabled_modules"])
            with no_writes():
                yield publish

    with monkeypatch.context() as scoped:
        scoped.setattr(transactions, "prepared_keys", disable_after_preparation)
        response = send(env, row, data)
    assert (response.status_code, response.data["code"]) == (404, "module_disabled")
    assert snapshot() == before
    env.space.enabled_modules.append("events")
    env.space.save(update_fields=["enabled_modules"])
    assert_success_once(env, row, data)


def test_closed_account_fence_refuses_before_provisioning_and_recovers(stage_env, settings):
    env = stage_env
    row, data = setup(env, settings)
    PiiAccountWriteFence.objects.update_or_create(user=env.manager, defaults={"state": "closed"})
    before = snapshot()
    with no_writes(), pytest.raises(PiiWriteFenced, match="Protected writes are temporarily unavailable"):
        stage_workflow.configure(event_id=env.event.pk, actor=env.manager, data=data, stage_form_id=row.pk)
    assert snapshot() == before
    PiiAccountWriteFence.objects.filter(user=env.manager).update(state="open")
    assert_success_once(env, row, data)


def test_failure_after_domain_write_rolls_back_provisioning_too(stage_env, settings, monkeypatch):
    env = stage_env
    row, data = setup(env, settings)
    original = transactions.Context.finish

    def interrupted(ctx, target, **extra):
        original(ctx, target, **extra)
        assert MakerspaceEncryptionKey.objects.filter(makerspace=env.space).count() == 1
        raise RuntimeError("interrupted after receipt")

    before = snapshot()
    with monkeypatch.context() as scoped:
        scoped.setattr(transactions.Context, "finish", interrupted)
        with pytest.raises(RuntimeError, match="interrupted after receipt"):
            send(env, row, data)
    assert snapshot() == before
    assert_success_once(env, row, data)


def test_original_prepare_guard_and_ordinary_non_events_creation_are_preserved(stage_env, settings, monkeypatch):
    env = stage_env
    setup(env, settings)
    original = tenant_preparation.prepare_tenant_key
    with transaction.atomic(), no_writes(), pytest.raises(PiiKeyUnavailable):
        original(env.space.pk)
    from apps.encryption.brokers.local import LocalMasterKeyBroker
    create = LocalMasterKeyBroker.create_dek

    def outside_transaction(broker, *args, **kwargs):
        assert connection.in_atomic_block is False
        return create(broker, *args, **kwargs)

    monkeypatch.setattr(LocalMasterKeyBroker, "create_dek", outside_transaction)
    context = original(env.space.pk)
    assert (context.makerspace_id, context.version) == (env.space.pk, 1)
    assert MakerspaceEncryptionKey.objects.filter(makerspace=env.space, status="active").count() == 1
    assert AuditLog.objects.filter(makerspace=env.space, action="encryption.dek_created").count() == 1
