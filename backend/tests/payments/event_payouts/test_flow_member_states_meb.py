"""MONEY-EVT-B (decision 1226): the payee owner's routes by state, over real HTTP as the owner.

Live = the owner changes their own payee data or document (exact response, exact audit delta); closed = the obligation is
settled, the payee data purged, the document already discarded or the upload window over. Each refusal changes nothing.
"""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.payments.event_payouts import payout_workflow
from apps.payments.event_payouts.attachment_models import FinanceAttachment
from apps.payments.event_payouts.cleanup_models import FinanceObjectCleanup
from apps.payments.event_payouts.obligation_models import EventPayoutObligation
from apps.payments.event_payouts.payee_models import EventPayeeRevision
from tests.payments.event_payouts.conftest import finance_bundle, request_for  # noqa: F401
from tests.payments.event_payouts.test_flow_roles_tenancy_meb import ORIGIN, _member_client
from tests.payments.event_payouts.test_ledger import ready_payee, record_data
from tests.payments.event_payouts.test_payee_file_list import document, payee

pytestmark = pytest.mark.django_db(transaction=True)


def _row(b):
    return EventPayoutObligation.objects.get(pk=b.obligation.pk)


def _audits(b, action):
    return AuditLog.objects.filter(makerspace=b.space, action=action).count()


def _send(client, verb, name, body, **kwargs):
    url = reverse(name, kwargs=kwargs)
    return getattr(client, verb)(url, body, format="json", HTTP_IDEMPOTENCY_KEY=body["operation_id"], **ORIGIN)


def _cmd(b, **fields):
    return {"operation_id": str(uuid4()), "expected_version": _row(b).version, **fields}


def _asset_cmd(b, asset):
    asset.refresh_from_db()
    return _cmd(b, expected_asset_version=asset.version, generation=asset.generation)


def _cleanup(b, asset):
    FinanceObjectCleanup.objects.create(source_makerspace_id=b.space.pk, asset_id=asset.pk, bucket="private-test",
                                        staging_key=asset.staging_key, object_key=asset.object_key)


def test_the_owner_discards_a_ready_document_once_and_a_second_discard_is_refused_exactly(finance_bundle):
    b = finance_bundle
    owner = _member_client(b.owner)
    asset = document(b, payee(b))
    _cleanup(b, asset)
    route = {"obligation_id": b.obligation.pk, "asset_id": asset.pk}
    live = _send(owner, "delete", "member-event-payee-file-detail", _asset_cmd(b, asset), **route)
    assert live.status_code == 200 and live.data["state"] == "expired" and live.data["asset_id"] == asset.pk
    assert _audits(b, "finance.attachment.discarded") == 1
    closed = _send(owner, "delete", "member-event-payee-file-detail", _asset_cmd(b, asset), **route)
    assert (closed.status_code, closed.data["code"]) == (409, "attached_finance_evidence_retained")
    assert _audits(b, "finance.attachment.discarded") == 1
    assert FinanceAttachment.objects.get(pk=asset.pk).state == "expired"


def test_the_owner_completes_an_open_upload_and_a_lapsed_one_is_refused_exactly(finance_bundle):
    b = finance_bundle
    owner = _member_client(b.owner)
    current = payee(b)
    fresh = document(b, current, state="initiated")
    live = _send(owner, "post", "member-event-payee-file-complete", _asset_cmd(b, fresh),
                 obligation_id=b.obligation.pk, asset_id=fresh.pk)
    assert live.status_code == 202 and live.data["state"] == "uploaded"
    assert _audits(b, "finance.attachment.upload_completed") == 1
    lapsed = document(b, current, state="initiated", name="lapsed.pdf")
    FinanceAttachment.objects.filter(pk=lapsed.pk).update(created_at=timezone.now() - timedelta(hours=25))
    closed = _send(owner, "post", "member-event-payee-file-complete", _asset_cmd(b, lapsed),
                   obligation_id=b.obligation.pk, asset_id=lapsed.pk)
    assert (closed.status_code, closed.data["code"]) == (409, "upload_expired")
    assert FinanceAttachment.objects.get(pk=lapsed.pk).state == "initiated"
    assert _audits(b, "finance.attachment.upload_completed") == 1


def test_the_owner_deletes_payee_data_only_once_it_is_paid_and_due_and_every_owner_command_then_refuses(finance_bundle, settings):
    b = finance_bundle
    owner = _member_client(b.owner)
    first = ready_payee(b)

    # closed to deletion while money is still owed: exact 423, nothing changes
    held = _send(owner, "delete", "member-event-payout-payee", _cmd(b), obligation_id=b.obligation.pk)
    assert (held.status_code, held.data["code"]) == (423, "payee_retained_for_unpaid_obligation")
    first.refresh_from_db()
    assert first.state == "current" and first.details != ""

    data = record_data(b.obligation, first, 150000)
    payout_workflow.record(request=request_for(b.actor, data), obligation_id=b.obligation.pk, data=data)
    assert _row(b).state == "settled"
    early = _send(owner, "delete", "member-event-payout-payee", _cmd(b), obligation_id=b.obligation.pk)
    assert (early.status_code, early.data["code"]) == (423, "payee_retention_active")  # paid, but the window is not over

    # live: paid and the purge date reached, the owner's delete purges the routing details and audits once
    EventPayeeRevision.objects.filter(pk=first.pk).update(purge_due_at=timezone.now() - timedelta(minutes=1))
    deleted = _send(owner, "delete", "member-event-payout-payee", _cmd(b), obligation_id=b.obligation.pk)
    assert deleted.status_code == 200
    first.refresh_from_db()
    assert first.state == "purged" and first.details == "" and _audits(b, "finance.event_payout.payee_purged") == 1
    again = _send(owner, "delete", "member-event-payout-payee", _cmd(b), obligation_id=b.obligation.pk)
    assert again.status_code == 200  # closed: nothing current is left, so the repeat purges and audits nothing more
    assert _audits(b, "finance.event_payout.payee_purged") == 1

    # closed: a settled obligation takes no new payee data, and a purged payee has nothing left to reveal
    settings.EVENT_PAYOUT_TENANT_POLICIES = {str(b.space.pk): {"templates": [["IN", "cash", "cash", 1]]}}
    before = (_row(b).version, AuditLog.objects.filter(makerspace=b.space).count())
    put = _cmd(b, expected_payee_version=None, country="IN", template_key="cash", template_version=1, method="cash",
               details={"holder_name": "Late owner"}, disclosure_version=1)
    refused = _send(owner, "put", "member-event-payout-payee", put, obligation_id=b.obligation.pk)
    assert (refused.status_code, refused.data["code"]) == (409, "payee_not_requested")
    reveal = _cmd(b, expected_payee_version=1, purpose="verify_routing", reason_code="routing_verification")
    gone = _send(owner, "post", "member-event-payee-reveal", reveal, obligation_id=b.obligation.pk)
    assert (gone.status_code, gone.data["code"]) == (410, "payee_details_purged")
    assert (_row(b).version, AuditLog.objects.filter(makerspace=b.space).count()) == before
