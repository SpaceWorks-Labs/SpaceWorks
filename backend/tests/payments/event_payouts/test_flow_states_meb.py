"""MONEY-EVT-B (decision 1226): the finance payout commands by object state, over real HTTP.

One obligation walks live -> settled. Live = a command that changes the row (exact response, exact version, exact audit
delta); closed = the same routes once the obligation is `settled` (fully paid), where each refuses with its own code and
changes nothing, except the hold route, which deliberately still accepts a safety hold on a settled obligation.
"""
import json
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.payments.event_payouts import eligibility_workflow
from apps.payments.event_payouts.eligibility_models import PayoutHold
from apps.payments.event_payouts.obligation_models import EventPayoutObligation
from apps.payments.event_payouts.payee_models import EventPayeeReview, EventPayeeRevision
from apps.payments.event_payouts.payout_models import EventPayoutEntry
from apps.payments.event_payouts.retention import purge_payees
from tests.modules.switch_matrix_object_helpers import client_for
from tests.payments.event_payouts.conftest import finance_bundle, request_for  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)
ORIGIN = {"HTTP_ORIGIN": "http://localhost:5000"}


def _row(b):
    return EventPayoutObligation.objects.get(pk=b.obligation.pk)


def _audits(b, action):
    return AuditLog.objects.filter(makerspace=b.space, action=action).count()


def _post(client, name, b, body):
    url = reverse(name, kwargs={"makerspace_id": b.space.pk, "obligation_id": b.obligation.pk})
    return client.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY=str(body["operation_id"]), **ORIGIN)


def _cmd(b, **fields):
    return {"operation_id": str(uuid4()), "expected_version": _row(b).version, **fields}


def _payee(b):
    return EventPayeeRevision.objects.create(obligation=_row(b), owner=b.owner, country="IN", template_key="cash",
        template_version=1, method="cash", details=json.dumps({"holder_name": "Private owner"}),
        submitted_at=timezone.now(), disclosure_version=1)


def _acknowledge(b):
    row = _row(b)
    data = {"operation_id": uuid4(), "expected_version": row.version, "eligibility_revision": row.eligibility_revision,
            "reason_code": "verified_attendance"}
    eligibility_workflow.acknowledge(request=request_for(b.actor, data), obligation_id=row.pk, data=data)


def _record(b, payee, amount, reference="CASH-MEB-1"):
    row = _row(b)
    return _cmd(b, amount_minor=amount, currency=row.currency, method="cash", reference=reference,
                paid_at=timezone.now().isoformat(), payee_revision=str(payee.pk), expected_payee_version=payee.version,
                eligibility_revision=row.eligibility_revision)


def _export(client, b):
    op = str(uuid4())
    return client.post(reverse("finance-event-payout-export", kwargs={"makerspace_id": b.space.pk}),
                       {"operation_id": op, "expected_version": 0, "obligation_ids": [str(b.obligation.pk)]},
                       format="json", HTTP_IDEMPOTENCY_KEY=op, **ORIGIN)


def test_a_payout_walks_from_correction_to_settled_and_each_command_then_refuses_exactly(finance_bundle):
    b = finance_bundle
    client = client_for(b.actor, b.space, False)
    _acknowledge(b)
    payee = _payee(b)

    # request-correction, live: a review row, one audit, the version moves; a verify is then refused.
    version = _row(b).version
    asked = _post(client, "finance-event-payee-request-correction", b, _cmd(
        b, payee_revision_id=str(payee.pk), expected_payee_version=payee.version, reason_code="fix_details", note="Confirm"))
    assert asked.status_code == 200 and asked.data["version"] == version + 1
    assert EventPayeeReview.objects.get(payee_revision=payee).kind == "correction_requested"
    assert _audits(b, "finance.event_payout.payee_correction") == 1
    payee.refresh_from_db()
    refused = _post(client, "finance-event-payee-verify", b, _cmd(
        b, payee_revision_id=str(payee.pk), expected_payee_version=payee.version))
    assert (refused.status_code, refused.data["code"]) == (409, "new_payee_revision_required")
    assert _audits(b, "finance.event_payout.payee_verified") == 0

    # verify, live: a fresh revision supersedes the one under correction.
    payee.state = "superseded"
    payee.save(update_fields=["state"])
    fresh = _payee(b)
    verified = _post(client, "finance-event-payee-verify", b, _cmd(
        b, payee_revision_id=str(fresh.pk), expected_payee_version=fresh.version))
    assert verified.status_code == 200
    fresh.refresh_from_db()
    assert fresh.verified_at is not None and _audits(b, "finance.event_payout.payee_verified") == 1

    # export, live: a masked checklist for the one verified, eligible obligation.
    exported = _export(client, b)
    assert exported.status_code == 201 and [r["obligation_id"] for r in exported.data["preview"]] == [str(b.obligation.pk)]
    assert "Private owner" not in json.dumps(exported.data) and _audits(b, "finance.event_payout.export_created") == 1

    # record, live: a partial payment, then the rest settles the obligation.
    first = _post(client, "finance-event-payout-record", b, _record(b, fresh, 100000))
    assert first.status_code == 200 and first.data["state"] == "open"
    assert EventPayoutEntry.objects.filter(obligation=b.obligation).count() == 1
    assert _audits(b, "finance.event_payout.recorded") == 1
    rest = _post(client, "finance-event-payout-record", b, _record(b, fresh, 50000))
    assert rest.status_code == 200 and _row(b).state == "settled" and _row(b).approved_minor == 150000

    # closed: settled, so each command refuses with its own code and nothing changes.
    fresh.refresh_from_db()  # closing the payee bumped its version
    before = (_row(b).version, EventPayoutEntry.objects.count(), AuditLog.objects.filter(makerspace=b.space).count())
    for name, body, status, code in (
        ("finance-event-payee-verify", _cmd(b, payee_revision_id=str(fresh.pk), expected_payee_version=fresh.version),
         409, "payee_not_requested"),
        ("finance-event-payee-request-correction", _cmd(b, payee_revision_id=str(fresh.pk),
            expected_payee_version=fresh.version, reason_code="fix_details", note="Confirm"), 409, "payee_not_requested"),
        ("finance-event-payout-acknowledge-eligibility", _cmd(b, eligibility_revision=_row(b).eligibility_revision,
            reason_code="verified_attendance"), 409, "eligibility_changed"),
        ("finance-event-payout-record", _record(b, fresh, 1, "CASH-MEB-OVER"), 400, "payout_exceeds_approval"),
    ):
        closed = _post(client, name, b, body)
        assert (closed.status_code, closed.data["code"]) == (status, code), name
    again = _export(client, b)
    assert (again.status_code, again.data["code"]) == (409, "export_selection_held")
    assert (_row(b).version, EventPayoutEntry.objects.count(), AuditLog.objects.filter(makerspace=b.space).count()) == before

    # reveal, closed: the paid-closed payee is purged after the retention window and the reveal is exactly 410.
    purge_payees(b.obligation.pk, now=_row(b).terminal_financial_at + timedelta(days=31))
    fresh.refresh_from_db()
    gone = _post(client, "finance-event-payee-reveal", b, _cmd(
        b, expected_payee_version=fresh.version, purpose="verify_routing", reason_code="routing_verification"))
    assert (gone.status_code, gone.data["code"]) == (410, "payee_details_purged")
    assert _audits(b, "finance.event_payout.payee_revealed") == 0

    # hold, closed: a safety hold is still accepted on a settled obligation (holds never wait on state).
    held = _post(client, "finance-event-payout-hold", b, _cmd(
        b, eligibility_revision=_row(b).eligibility_revision, kind="retention", reason_code="legal_review",
        hold_until=(timezone.now() + timedelta(days=30)).isoformat(), evidence_refs=[]))
    assert held.status_code == 200 and PayoutHold.objects.filter(obligation=b.obligation, action="hold").count() == 1


def test_an_amendment_is_live_once_and_the_same_entry_cannot_be_amended_twice(finance_bundle):
    b = finance_bundle
    client = client_for(b.actor, b.space, False)
    _acknowledge(b)
    payee = _payee(b)
    verified = _post(client, "finance-event-payee-verify", b, _cmd(
        b, payee_revision_id=str(payee.pk), expected_payee_version=payee.version))
    assert verified.status_code == 200
    payee.refresh_from_db()
    entry = _post(client, "finance-event-payout-record", b, _record(b, payee, 100000)).data["entry_id"]
    url = reverse("finance-event-payout-amend", kwargs={"makerspace_id": b.space.pk, "entry_id": entry})

    def amend(amount):
        row = _row(b)
        body = _cmd(b, amount_minor=amount, currency=row.currency, method="cash", reference="CASH-MEB-1",
                    paid_at=timezone.now().isoformat(), payee_revision=str(payee.pk),
                    expected_payee_version=payee.version, eligibility_revision=row.eligibility_revision,
                    reason_code="recording_error", is_void=False)
        return client.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY=body["operation_id"], **ORIGIN)

    live = amend(90000)
    assert live.status_code == 200 and live.data["entry_id"] != entry
    assert EventPayoutEntry.objects.get(pk=live.data["entry_id"]).amends_id == UUID(entry)
    assert _audits(b, "finance.event_payout.amended") == 1
    count = EventPayoutEntry.objects.count()
    closed = amend(80000)  # the original entry already has an amendment: it is no longer the tip
    assert (closed.status_code, closed.data["code"]) == (409, "payout_tip_changed")
    assert EventPayoutEntry.objects.count() == count and _audits(b, "finance.event_payout.amended") == 1
