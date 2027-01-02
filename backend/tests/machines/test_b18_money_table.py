"""backend-B18 r2: the money table. Every step of a job against every state of its one charge.

States: none (nothing raised: pay at completion), unpaid, paying (a live checkout), paid,
offered (a refund case is open), refunded, waived. A state that a step cannot meet is left out of
that step's row and named in UNREACHABLE, so a missing cell is a decision, not an oversight.

Outcomes: voided = the pending charge is canceled; owed = one open case for the whole balance;
kept = the charge and its cases are untouched; difference = a case for what the run did not use;
new_charge = completion raised this job's own charge; refused = the step is not allowed;
covered / charged = whether the re-run is paid by the original's charge.
"""
import pytest
from django.utils import timezone

from apps.machines import role_scope, service_workflow_review as review
from apps.machines.models import MachineServiceRequest
from apps.machines.service_errors import ServiceInvalidTransition
from apps.machines.service_workflow import accept, cancel, complete, create_reprint, fail, reject, start
from apps.payments.models import Payment, RefundCase
from apps.payments.refund_policy import refundable_balance
from tests.machines.b18_money import STATES, build, charges

pytestmark = pytest.mark.django_db
S = MachineServiceRequest.Status
ALL = dict.fromkeys(STATES, "kept")
SETTLED_STAGES = ("unpaid", "paying")  # a prepaid job cannot queue, run or fail before it is paid


def _row(default=ALL, without=(), **cells):
    return {state: outcome for state, outcome in {**default, **cells}.items() if state not in without}


GIVEN_UP = _row(unpaid="voided", paying="voided", paid="owed", offered="owed")
TABLE = {
    "reject": _row(GIVEN_UP),
    "cancel": _row(GIVEN_UP),
    "member_cancel": _row(GIVEN_UP),
    "cancel_queued": _row(GIVEN_UP, without=SETTLED_STAGES),
    "cancel_running": _row(GIVEN_UP, without=SETTLED_STAGES),
    "expire": _row(unpaid="voided", paying="voided", without=("none",)),
    "queue_sweep": _row(unpaid="refused", paying="refused", offered="refused", refunded="refused",
                        without=("none",)),
    "request_changes": _row(paid="refused", offered="refused", refunded="refused", waived="refused",
                            without=SETTLED_STAGES),
    "accept_sent_back": _row(none="refused", unpaid="refused", paying="refused", offered="refused",
                             refunded="refused"),
    "start": _row(offered="refused", refunded="refused", without=SETTLED_STAGES),
    "complete": _row(none="new_charge", without=SETTLED_STAGES),
    "fail_space": _row(without=SETTLED_STAGES),
    # The type's member-fault charge defaults to nothing, so a paid quote is owed back as a difference.
    "fail_member": _row(paid="difference", without=SETTLED_STAGES),
    "fail_unknown": _row(without=SETTLED_STAGES),
    "reprint_space": _row(none="charged", paid="covered", waived="covered", offered="charged",
                          refunded="charged", without=SETTLED_STAGES),
    "reprint_unknown": _row(none="charged", paid="covered", waived="covered", offered="charged",
                            refunded="charged", without=SETTLED_STAGES),
    "reprint_member": _row(dict.fromkeys(STATES, "charged"), without=SETTLED_STAGES),
    "reprint_names_member": _row(dict.fromkeys(STATES, "charged"), paid="charged_difference",
                                 without=SETTLED_STAGES),
}
STAGE = {"reject": "approved", "cancel": "approved", "member_cancel": "approved", "expire": "approved",
         "queue_sweep": "approved", "request_changes": "accepted", "accept_sent_back": "accepted",
         "cancel_queued": "accepted", "start": "accepted", "cancel_running": "running", "complete": "running",
         "fail_space": "running", "fail_member": "running", "fail_unknown": "running",
         "reprint_space": "failed_space", "reprint_unknown": "failed_unknown", "reprint_member": "failed_member",
         "reprint_names_member": "failed_unknown"}
CELLS = [(step, state, outcome) for step, row in TABLE.items() for state, outcome in row.items()]


def _fail(w, row, cause):
    return fail(row, w.staff, reason="Run failed", percent_complete=50, actual_minutes=5, consumptions=[],
                code="other", fault=cause)


def _sweep(w, row):
    return review.promote_prepaid(row)


def _expire(w, row):
    past = timezone.now() - timezone.timedelta(days=1)
    MachineServiceRequest.objects.filter(pk=row.pk).update(quote_expires_at=past)
    return review.decline_quote(row, None, expired=True)


def _send_back(w, row):
    """A prepaid job waiting again after changes; a late payment can leave it in any charge state."""
    row.status, row.quote_snapshot, row.quote_digest, row.quote_approved_at, row.prepay = S.PENDING, None, "", None, True
    row.save(update_fields=["status", "quote_snapshot", "quote_digest", "quote_approved_at", "prepay"])
    return accept(row, w.staff, estimated_minutes=20)


STEPS = {
    "reject": lambda w, row: reject(row, w.staff, reason="No"),
    "cancel": lambda w, row: cancel(row, w.staff),
    "member_cancel": lambda w, row: cancel(row, w.member, by_owner=True),
    "cancel_queued": lambda w, row: cancel(row, w.staff),
    "cancel_running": lambda w, row: cancel(row, w.staff),
    "expire": _expire,
    "queue_sweep": _sweep,
    "request_changes": lambda w, row: review.request_changes(row, w.staff, code="other", message="Again"),
    "accept_sent_back": _send_back,
    "start": lambda w, row: start(row, w.staff, role_scope.EXEMPT, machine_id=w.machines[0].pk),
    "complete": lambda w, row: complete(row, w.staff, actual_minutes=20, consumptions=[]),
    "fail_space": lambda w, row: _fail(w, row, "space"),
    "fail_member": lambda w, row: _fail(w, row, "member"),
    "fail_unknown": lambda w, row: _fail(w, row, ""),
    "reprint_space": lambda w, row: create_reprint(row, w.staff),
    "reprint_unknown": lambda w, row: create_reprint(row, w.staff),
    "reprint_member": lambda w, row: create_reprint(row, w.staff),
    "reprint_names_member": lambda w, row: create_reprint(row, w.staff, fault="member"),
}


def _money(row):
    payments = sorted(charges(row).values_list("pk", "status"))
    cases = sorted(RefundCase.objects.filter(payment_id__in=[pk for pk, _ in payments])
                   .values_list("pk", "status", "due_amount"))
    return payments, cases


@pytest.mark.parametrize("step,state,outcome", CELLS, ids=[f"{step}-{state}" for step, state, _ in CELLS])
def test_money_table(step, state, outcome, monkeypatch):
    from apps.payments import reconciliation, reconciliation_rail
    for module in (reconciliation, reconciliation_rail):
        monkeypatch.setattr(module, "_expire_checkout_best_effort", lambda *_, **__: True)
    w, row, payment = build(f"b18t-{abs(hash((step, state))) % 10 ** 8}", state, STAGE[step])
    before = _money(row)

    if outcome == "refused":
        if step == "queue_sweep":
            assert (STEPS[step](w, row) or row).status == S.QUOTED
        else:
            with pytest.raises(ServiceInvalidTransition):
                STEPS[step](w, row)
        assert _money(row) == before
        return

    result = STEPS[step](w, row)
    after = _money(row)
    if outcome == "kept":
        assert after == before
    elif outcome == "voided":
        assert [status for _, status in after[0]] == [Payment.Status.CANCELED]
    elif outcome == "owed":
        fresh = Payment.objects.get(pk=payment.pk)
        open_cases = RefundCase.objects.filter(payment=fresh, status__in=RefundCase.ACTIVE_STATUSES)
        assert [case.due_amount for case in open_cases] == [refundable_balance(fresh)]
    elif outcome == "difference":
        assert RefundCase.objects.get(payment=payment).reason_code == RefundCase.ReasonCode.QUOTE_DIFFERENCE
    elif outcome == "new_charge":
        assert before[0] == [] and [status for _, status in after[0]] == [Payment.Status.PENDING]
    elif outcome == "charged_difference":  # the late member fault also returns what the run did not use
        assert result.prepay is False
        assert RefundCase.objects.get(payment=payment).reason_code == RefundCase.ReasonCode.QUOTE_DIFFERENCE
    else:
        assert result.prepay is (outcome == "covered")
        assert after == before  # a re-run raises nothing when it is created
