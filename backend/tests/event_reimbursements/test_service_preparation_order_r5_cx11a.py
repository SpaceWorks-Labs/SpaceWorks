"""Direct participant and finance commands refuse before mandatory key preparation."""
from datetime import timedelta
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet

from apps.accounts import reauthentication
from apps.audit.models import AuditLog
from apps.encryption import services, tenant_preparation
from apps.encryption.cache import dek_cache
from apps.encryption.models import MakerspaceEncryptionKey
from apps.event_reimbursements import programme_workflow, request_workflow, transactions
from apps.event_reimbursements.config_models import ReimbursementProgramme
from apps.event_reimbursements.request_models import GrantRequest
from apps.events.models import EventCommandReceipt
from apps.makerspaces.guards import SurfaceOff
from apps.payments.event_payouts.errors import PayoutError
from tests.accounts.account_factories import make_staff
from tests.accounts.test_reauthentication import PASSWORD, request as session_request
from tests.event_reimbursements.conftest import cmd
from tests.events.checkin_helpers import make_event, make_member, register
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_writes
from tests.modules.test_switch_matrix_objects_rest_support import domain_rows

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events,
              pytest.mark.area_event_reimbursements]


@pytest.mark.parametrize("key", ["events", "event_reimbursements"])
@pytest.mark.parametrize("kind", ["participant", "finance"])
@pytest.mark.parametrize("provisioned", [False, True], ids=["cold-key", "existing-key"])
def test_direct_service_checks_live_modules_before_preparing_keys(settings, monkeypatch, key, kind, provisioned):
    # Seed dual-readable legacy participation without ever provisioning a key.
    settings.PII_ENCRYPTION_ENABLED = False
    settings.PII_KEY_BROKER = "local"
    settings.PII_MASTER_KEY = Fernet.generate_key().decode()
    settings.PII_SEARCH_HASH_KEY = ""
    dek_cache.clear()
    space = live_space("reimbursement-service-order", MODULE_KEYS)
    manager = make_staff(space, username="service-finance", password=PASSWORD)
    owner = make_member(space, username="service-owner")
    event = make_event(space, registration_audience="accounts")
    registration = register(event, owner if kind == "participant" else manager)
    finance = session_request(manager)
    reauthentication.verify(finance, password=PASSWORD)
    if kind == "participant":
        programme = ReimbursementProgramme.objects.create(event=event, enabled=True, currency="INR",
            claim_due_at=event.ends_at + timedelta(days=30), created_by=manager, approved_by=manager,
            initialization_operation_id=uuid4(), initialization_digest="a" * 64)
        data = cmd()
        member_session = session_request(owner, surface="member")

        def invoke():
            return request_workflow.create_draft(event_id=event.pk, actor=owner,
                request=member_session, data=data)
    else:
        data = cmd(currency="INR", initial_total_minor=0, initial_settings={})

        def invoke():
            return programme_workflow.create_or_get(request=finance, event_id=event.pk, data=data)

    keys = MakerspaceEncryptionKey.objects.filter(makerspace=space)
    assert keys.count() == 0
    if provisioned:
        tenant_preparation.prepare_tenant_key(space.pk)
    dek_cache.clear()
    retained_keys = list(keys.order_by("pk").values())
    before, audits = domain_rows(), AuditLog.objects.count()
    calls = []

    def forbidden(*args, **kwargs):
        calls.append("preparation-or-broker")
        raise AssertionError("A disabled service must not prepare keys or contact the broker")

    switched = disable(space, key)
    with monkeypatch.context() as blocked:
        blocked.setattr(transactions, "prepare_tenant_key", forbidden)
        blocked.setattr(tenant_preparation, "prepare_tenant_key", forbidden)
        blocked.setattr(services, "configured_broker", forbidden)
        blocked.setattr(services, "broker_for_backend", forbidden)
        with no_writes(), pytest.raises(SurfaceOff) as error:
            invoke()
        assert error.value.status_code == 404
        assert str(error.value.detail["code"]) == "module_disabled"
        assert str(error.value.detail["module"]) == key
        assert error.value.key == key
        assert calls == []
        assert list(keys.order_by("pk").values()) == retained_keys
        assert keys.count() == int(provisioned)
        assert EventCommandReceipt.objects.filter(event=event).count() == 0
        assert GrantRequest.objects.filter(event=event).count() == 0
        assert AuditLog.objects.count() == audits
        assert domain_rows() == before
    restore(space, *switched)
    assert domain_rows() == before
    result = invoke()
    assert result["version"] == 1
    if kind == "participant":
        draft = GrantRequest.objects.get(pk=result["id"])
        assert (result["state"], draft.state, draft.member_id, draft.registration_id, draft.programme_id) == (
            "draft", "draft", owner.pk, registration.pk, programme.pk)
        action = "event.reimbursement.request_draft_created"
    else:
        programme = ReimbursementProgramme.objects.get(pk=result["id"])
        assert (result["state"], result["created"], programme.enabled, programme.currency) == (
            "configured", True, False, "INR")
        action = "event.reimbursement.programme_initialized"
    assert EventCommandReceipt.objects.get(event=event, operation_uuid=data["operation_id"]).response_reference == result
    assert AuditLog.objects.filter(makerspace=space, action=action).count() == 1
    assert keys.count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="encryption.dek_created").count() == 1
    assert not tenant_preparation.holds_tenant_key(space.pk)
    dek_cache.clear()


@pytest.mark.parametrize("key", ["events", "event_reimbursements"])
def test_private_event_nonparticipant_standing_precedes_switch_and_preparation(settings, monkeypatch, key):
    settings.PII_ENCRYPTION_ENABLED = False
    space = live_space("private-reimbursement-order", MODULE_KEYS)
    owner, outsider = make_member(space, username="owner"), make_member(space, username="outsider")
    event = make_event(space, is_public=False)
    register(event, owner)
    session = session_request(outsider, surface="member")
    data, calls = cmd(), []

    def forbidden(*args, **kwargs):
        calls.append("preparation-or-broker")
        raise AssertionError("A nonparticipant must not prepare keys")

    monkeypatch.setattr(transactions, "prepare_tenant_key", forbidden)
    monkeypatch.setattr(services, "configured_broker", forbidden)
    monkeypatch.setattr(services, "broker_for_backend", forbidden)
    before = domain_rows()
    switched = None
    for enabled in (True, False, True):
        if not enabled:
            switched = disable(space, key)
        elif switched is not None:
            restore(space, *switched)
        with no_writes(), pytest.raises(PayoutError) as error:
            request_workflow.create_draft(event_id=event.pk, actor=outsider, request=session, data=data)
        assert error.value.status_code == 404
        assert str(error.value.detail["code"]) == "not_found"
        assert calls == []
        assert not MakerspaceEncryptionKey.objects.filter(makerspace=space).exists()
        assert EventCommandReceipt.objects.filter(event=event).count() == 0
        assert domain_rows() == before
