"""Backend R2 finding 1: deadline publication follows locked admission."""
from contextlib import contextmanager
from datetime import timedelta

import pytest
from django.apps import apps
from django.db import connection
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.encryption import tenant_preparation
from apps.encryption.brokers.local import LocalMasterKeyBroker
from apps.encryption.models import MakerspaceEncryptionKey
from apps.event_reimbursements import tasks
from apps.event_reimbursements.claim_models import ReimbursementClaim
from apps.event_reimbursements.config_models import ReimbursementProgramme
from apps.events.models import EventCommandReceipt
from apps.makerspaces.guards import SurfaceOff
from tests.modules.test_switch_matrix_objects_ev_support import no_writes
from .helpers import accepted

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_event_reimbursements,
              pytest.mark.area_events]


def snapshot():
    models = [*apps.get_app_config("event_reimbursements").get_models(),
              MakerspaceEncryptionKey, EventCommandReceipt, AuditLog]
    return {model._meta.label: list(model.objects.order_by("pk").values()) for model in models}


def pending(world, settings, monkeypatch, encrypted):
    award = accepted(world)
    # Retained key material still decrypts the legacy attachment, but no active
    # key exists. No key deletion or encryption-guard bypass is used in setup.
    assert MakerspaceEncryptionKey.objects.filter(makerspace=world.space, status="active").count() == 1
    MakerspaceEncryptionKey.objects.filter(makerspace=world.space, status="active").update(status="rotated")
    settings.PII_ENCRYPTION_ENABLED = encrypted
    monkeypatch.setattr(timezone, "now", lambda: world.event.ends_at + timedelta(days=1))
    create, unwrap = LocalMasterKeyBroker.create_dek, LocalMasterKeyBroker.unwrap_dek

    def outside_atomic(method):
        def checked(broker, *args, **kwargs):
            assert connection.in_atomic_block is False
            return method(broker, *args, **kwargs)
        return checked

    monkeypatch.setattr(LocalMasterKeyBroker, "create_dek", outside_atomic(create))
    monkeypatch.setattr(LocalMasterKeyBroker, "unwrap_dek", outside_atomic(unwrap))
    advance = tasks.advance_deadlines_locked

    def with_mandatory_custody(ctx, **kwargs):
        key = tenant_preparation.prepared_tenant_key(world.space.pk)
        assert key.makerspace_id == world.space.pk
        assert MakerspaceEncryptionKey.objects.filter(makerspace=world.space,
            version=key.version, status="active").count() == 1
        return advance(ctx, **kwargs)

    monkeypatch.setattr(tasks, "advance_deadlines_locked", with_mandatory_custody)
    assert ReimbursementClaim.objects.filter(award=award).count() == 0
    return award


def assert_retry(world, award, keys_before, audits_before, encrypted):
    assert tasks.sweep_one(event_id=world.event.pk, award_id=award.pk) is True
    claim = ReimbursementClaim.objects.get(award=award)
    assert (claim.state, claim.member_id, claim.event_id) == ("open", world.owner.pk, world.event.pk)
    assert claim.__dict__["draft_payload"].startswith("pii:gcm:v1:") is encrypted
    assert MakerspaceEncryptionKey.objects.filter(makerspace=world.space).count() == keys_before + 1
    assert MakerspaceEncryptionKey.objects.filter(makerspace=world.space, status="active").count() == 1
    created = AuditLog.objects.filter(makerspace=world.space, action="encryption.dek_created")
    assert created.count() == audits_before + 1
    assert tasks.sweep_one(event_id=world.event.pk, award_id=award.pk) is True
    assert ReimbursementClaim.objects.filter(award=award).count() == 1
    assert created.count() == audits_before + 1
    assert AuditLog.objects.filter(makerspace=world.space, action="event.reimbursement.claim_opened").count() == 1
    assert not tenant_preparation.holds_tenant_key(world.space.pk)


@pytest.mark.parametrize("encrypted", [False, True], ids=["mandatory-only", "optional-on"])
@pytest.mark.parametrize("gate", ["events", "event_reimbursements", "programme"])
def test_sweep_locked_refusal_publishes_nothing_then_retry_provisions_once(
        world, settings, monkeypatch, encrypted, gate):
    award = pending(world, settings, monkeypatch, encrypted)
    keys_before = MakerspaceEncryptionKey.objects.filter(makerspace=world.space).count()
    audits_before = AuditLog.objects.filter(makerspace=world.space, action="encryption.dek_created").count()
    before = snapshot()
    original = tasks.prepared_boundary
    modules = list(world.space.enabled_modules)

    @contextmanager
    def disable_after_preparation(*args, **kwargs):
        with original(*args, **kwargs) as publish:
            if gate == "programme":
                ReimbursementProgramme.objects.filter(pk=world.programme.pk).update(enabled=False)
            else:
                world.space.enabled_modules = [key for key in modules if key != gate]
                world.space.save(update_fields=["enabled_modules"])
            with no_writes():
                yield publish

    with monkeypatch.context() as scoped:
        scoped.setattr(tasks, "prepared_boundary", disable_after_preparation)
        if gate == "programme":
            assert tasks.sweep_one(event_id=world.event.pk, award_id=award.pk) is False
        else:
            with pytest.raises(SurfaceOff) as caught:
                tasks.sweep_one(event_id=world.event.pk, award_id=award.pk)
            assert (caught.value.status_code, caught.value.detail["code"]) == (404, "module_disabled")
            assert caught.value.detail["module"] == gate
    if gate == "programme":
        ReimbursementProgramme.objects.filter(pk=world.programme.pk).update(enabled=True)
    else:
        world.space.enabled_modules = modules
        world.space.save(update_fields=["enabled_modules"])
    assert snapshot() == before
    assert_retry(world, award, keys_before, audits_before, encrypted)


@pytest.mark.parametrize("encrypted", [False, True], ids=["mandatory-only", "optional-on"])
def test_sweep_failure_after_claim_write_rolls_back_key_audit_and_domain(
        world, settings, monkeypatch, encrypted):
    award = pending(world, settings, monkeypatch, encrypted)
    keys_before = MakerspaceEncryptionKey.objects.filter(makerspace=world.space).count()
    audits_before = AuditLog.objects.filter(makerspace=world.space, action="encryption.dek_created").count()
    before = snapshot()
    original = tasks.advance_deadlines_locked

    def interrupted(ctx, **kwargs):
        original(ctx, **kwargs)
        assert ReimbursementClaim.objects.filter(award=award).count() == 1
        assert MakerspaceEncryptionKey.objects.filter(makerspace=world.space, status="active").count() == 1
        raise RuntimeError("interrupted after claim")

    with monkeypatch.context() as scoped:
        scoped.setattr(tasks, "advance_deadlines_locked", interrupted)
        with pytest.raises(RuntimeError, match="interrupted after claim"):
            tasks.sweep_one(event_id=world.event.pk, award_id=award.pk)
    assert snapshot() == before
    assert_retry(world, award, keys_before, audits_before, encrypted)
