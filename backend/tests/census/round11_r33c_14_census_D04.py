"""Round 33 lane C, shard 14 (decisions 627, 760, 1016): event payouts - export batch lifetime and payee purge due date.

``_bundle`` is the ``finance_bundle`` pytest fixture of ``tests/payments/event_payouts/conftest.py`` ported into a plain function (``patch`` stands in for ``settings`` / ``monkeypatch``; the conftest
is NOT changed). It is built with the clock frozen at the scenario's day start so every stored time (event, receipt, payee) lives in the same 2024 timeline as the probes. The payee comes from
``test_ledger.ready_payee`` (the real acknowledge / review services), the money from the real ``payout_workflow.record`` (an append-only ledger entry), the batch from the real ``exports.create``.
These run in autocommit (``TRANSACTIONAL_CASES``), as the module's own suite does.

* ``exports.create``          the batch lives 24 ELAPSED hours from the call: ``expires_at == now + 24 h``
* ``exports.download``        a ready batch downloads while ``now < expires_at`` (strict): the CSV at ``expires_at - 1us``, ``export_expired`` (410) at ``expires_at``
* ``retention.purge_payees``  a settled obligation's payee is purged once ``purge_due_at <= now`` (inclusive): nothing at ``purge_due_at - 1us``, one revision purged at ``purge_due_at``
"""
from copy import deepcopy
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

HOUR = timedelta(hours=1)


def _bundle(patch, case):
    from cryptography.fernet import Fernet
    from django.conf import settings
    from apps.accounts.models import User
    from apps.encryption.cache import dek_cache
    from apps.events.models import Event
    from apps.makerspaces.models import Makerspace
    from apps.payments.event_payouts import preflight
    from apps.payments.event_payouts.attachment_models import FinanceAttachment
    from apps.payments.event_payouts.cleanup_models import FinanceObjectCleanup
    from apps.payments.event_payouts.decision_workflow import create_locked
    from apps.payments.event_payouts.receipt_models import ReceiptAllocation, ReceiptUse
    from tests.payments.event_payouts.conftest import C, domain_boundary
    from tests.return_helpers import make_member
    freeze(patch, case.bounds[0])
    for name, value in (("PII_ENCRYPTION_ENABLED", False), ("PII_KEY_BROKER", "local"), ("PII_MASTER_KEY", Fernet.generate_key().decode()),
                        ("PII_SEARCH_HASH_KEY", ""), ("AWS_STORAGE_BUCKET_NAME", "private-test")):
        patch.setattr(settings, name, value, raising=False)
    dek_cache.clear()
    suffix = uuid4().hex[:8]
    space = Makerspace.objects.create(name="Core finance", slug="core-finance-" + suffix, timezone="America/New_York",
                                      enabled_modules=["request_workflow", "staff_admin"])
    actor = make_member("payout-manager-" + suffix, space)
    owner = User.objects.create_user(username="payout-owner-" + suffix, account_kind="member", email=f"owner-{suffix}@example.test")
    from django.utils import timezone
    now = timezone.now()
    event = Event.objects.create(makerspace=space, title="Ordinary event", starts_at=now - timedelta(days=3), ends_at=now - timedelta(days=2))
    summary = deepcopy(C["core_evidence"]["decision_summary"])
    summary["decision"]["actor_id"] = actor.pk
    summary["eligibility"]["registration_id"] = None
    summary["eligibility"]["checkin_event_id"] = None
    summary["eligibility"]["correction_watermark"] = None
    asset = FinanceAttachment.objects.create(
        makerspace=space, event=event, event_id_snapshot=event.pk, event_title_snapshot=event.title, owner_member=owner, purpose="reimbursement_receipt",
        binding_kind="claim", binding_uuid=UUID(summary["source"]["claim_uuid"]), question_id="receipt", state="attached", generation=1, expected_bytes=10,
        actual_bytes=10, declared_mime="application/pdf", canonical_mime="application/pdf", sha256="a" * 64, original_filename="private receipt.pdf",
        staging_key="finance/staging/fixture", object_key="finance/final/fixture", scan_status="skipped", scanner_policy="none",
        scanner_version="policy-none-v1", attached_at=now, retention_policy_revision=1, retention_days_snapshot=2555)
    use = ReceiptUse.objects.create(makerspace=space, sha256=asset.sha256, original_currency="INR", declared_total_minor=175000)
    ReceiptAllocation.objects.create(receipt_use=use, use_version=1, claim_uuid=asset.binding_uuid, line_uuid=UUID(summary["lines"][0]["line_uuid"]),
                                     amount_minor=175000)
    summary["lines"][0]["receipt"].update(attachment_id=asset.pk, receipt_use_id=use.pk)
    FinanceObjectCleanup.objects.create(source_makerspace_id=space.pk, asset_id=asset.pk, bucket="private-test", staging_key=asset.staging_key,
                                        object_key=asset.object_key)
    bundle = SimpleNamespace(space=space, actor=actor, owner=owner, event=event, snapshot=summary, asset=asset)
    with domain_boundary(bundle):
        bundle.obligation = create_locked(makerspace=space, event=event, owner=owner, actor=actor, operation_id=uuid4(), decision_summary=summary)
    bundle.facts = preflight.Facts(summary["eligibility"], True, True, True, True, True)
    patch.setattr(preflight, "_provider", SimpleNamespace(read=lambda **kwargs: bundle.facts))
    return bundle


def _batch(patch, case, at):
    from apps.payments.event_payouts import exports
    from tests.payments.event_payouts.conftest import request_for
    from tests.payments.event_payouts.test_ledger import ready_payee
    b = _bundle(patch, case)
    ready_payee(b)
    freeze(patch, at)
    data = {"operation_id": uuid4(), "expected_version": 0, "obligation_ids": [b.obligation.pk]}
    request = request_for(b.actor, data)
    return b, request, exports.create(request=request, makerspace_id=b.space.pk, data=data)


def export_create(invoke, case, patch):
    from apps.payments.event_payouts.export_models import PayoutExportBatch
    from tests.payments.event_payouts.conftest import request_for
    from tests.payments.event_payouts.test_ledger import ready_payee
    b = _bundle(patch, case)
    ready_payee(b)
    end = case.bounds[1]
    for at in (end - EDGE, end):
        freeze(patch, at)
        data = {"operation_id": uuid4(), "expected_version": 0, "obligation_ids": [b.obligation.pk]}
        result = invoke(request=request_for(b.actor, data), makerspace_id=b.space.pk, data=data)
        assert PayoutExportBatch.objects.get(pk=result["id"]).expires_at == at + 24 * HOUR, (case.name, at)


def export_download(invoke, case, patch):
    from apps.payments.event_payouts.errors import PayoutError
    from apps.payments.event_payouts.export_models import PayoutExportBatch
    from tests.payments.event_payouts.conftest import request_for
    end = case.bounds[1]
    b, request, result = _batch(patch, case, end)
    expires = PayoutExportBatch.objects.get(pk=result["id"]).expires_at
    assert expires == end + 24 * HOUR, (case.name, expires)
    def fresh_request():  # a finance session is bound to the clock it was stamped at
        return request_for(b.actor, {"operation_id": uuid4()})
    freeze(patch, expires - EDGE)
    payload = invoke(request=fresh_request(), makerspace_id=b.space.pk, batch_id=result["id"])
    assert "Private owner" not in payload and payload.splitlines(), (case.name, "downloads while live")
    freeze(patch, expires)
    try:
        invoke(request=fresh_request(), makerspace_id=b.space.pk, batch_id=result["id"])
        raised = None
    except PayoutError as refusal:
        raised = str(refusal.detail["code"])
    assert raised == "export_expired", (case.name, raised)


def purge(invoke, case, patch):
    from apps.payments.event_payouts import payout_workflow
    from apps.payments.event_payouts.payee_models import EventPayeeRevision
    from tests.payments.event_payouts.conftest import request_for
    from tests.payments.event_payouts.test_ledger import ready_payee, record_data
    b = _bundle(patch, case)
    payee = ready_payee(b)
    freeze(patch, case.bounds[1])
    data = record_data(b.obligation, payee, 150000)  # the fully paid amount of the module's own purge test
    payout_workflow.record(request=request_for(b.actor, data), obligation_id=b.obligation.pk, data=data)
    due = EventPayeeRevision.objects.get(pk=payee.pk).purge_due_at
    assert due is not None, (case.name, "a settled obligation schedules the purge")
    assert invoke(b.obligation.pk, now=due - EDGE) == 0, (case.name, "before due")
    assert EventPayeeRevision.objects.get(pk=payee.pk).state != "purged"
    assert invoke(b.obligation.pk, now=due) == 1, (case.name, "at due")
    assert EventPayeeRevision.objects.get(pk=payee.pk).state == "purged"


_K = (("exports", "create", export_create), ("exports", "download", export_download), ("retention", "purge_payees", purge))
CASES = {key("payments.event_payouts." + module, name): callable_case(key("payments.event_payouts." + module, name), fn) for module, name, fn in _K}
TRANSACTIONAL_CASES = frozenset(CASES)
DATABASE_CASES = set(CASES) - TRANSACTIONAL_CASES  # an autocommit case must not also be a plain database case (the registry gives the plain mark precedence)
