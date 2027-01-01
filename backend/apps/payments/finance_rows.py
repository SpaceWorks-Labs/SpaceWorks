"""Every money movement of one space as normalized rows, for the finance-ledger reports.

Four sources, each read once and never double-counted (#94):

* member charges collected (`Payment`, the effective online capture or offline receipt)
  -> `income`;
* refunds that actually went back (succeeded, not superseded) -> `refunds` (money out);
* finance-ledger entries (`LedgerEntry`, not void) -> `other_income` or `expenses`;
* event reimbursement and prize payouts (`EventPayoutEntry`, effective, not void)
  -> `payouts` (money out, events).

Each row carries its `domain` and, for machine money, its `machine_type_id`, so the
per-area visibility of #100 filters rows here rather than in each report.
"""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from apps.payments.finance_scope import PAYMENT_DOMAINS
from apps.payments.constants import ONLINE_PAYMENT_PROVIDERS

COLUMNS = ("income", "refunds", "other_income", "expenses", "payouts")
MONEY_IN = ("income", "other_income")


@dataclass(frozen=True)
class MoneyRow:
    at: object
    column: str
    domain: str
    currency: str
    amount: Decimal
    machine_type_id: int | None = None
    event_id: int | None = None
    category: str = ""
    account: str = "bank"
    provider: str = ""
    method: str = ""
    subject_type: str = ""
    row_id: str = ""
    #: The charge's subject id (member charges only), so a grouped view can place machine
    #: money on its machine (decision 241) without re-reading the payment.
    subject_id: int | None = None
    #: What recorded a ledger entry or payout (`ledger_sources`); a member charge is open to every staff session.
    source_kind: str = "manual"


def _machine_types(makerspace_id, payment_subjects):
    """Machine type id per machine-service request id (assigned machine, bucket, then queue)."""
    if not payment_subjects:
        return {}
    from apps.machines.models import MachineServiceRequest

    rows = MachineServiceRequest.objects.filter(makerspace_id=makerspace_id, pk__in=payment_subjects).values_list(
        "pk", "assigned_machine__machine_type_id", "bucket__machine__machine_type_id", "queue__machine_type_id")
    return {pk: next((value for value in types if value), None) for pk, *types in rows}


def _session_types(makerspace_id, session_ids):
    """Lane L23: machine type id per machine session id (frozen on the session)."""
    if not session_ids:
        return {}
    from apps.machines.models import MachineSession

    return dict(MachineSession.objects.filter(makerspace_id=makerspace_id, pk__in=session_ids)
                .values_list("pk", "machine_type_id"))


def _account(method):
    return "cash" if method == "cash" else "bank"


def money_rows(space, date_range=None, *, payer_ids=None):
    """Yield `MoneyRow`s for one space inside `date_range` (the report window)."""
    from apps.operations.reports_finance_sources import finance_sources

    collected, refunded = [], []
    for _space, row in finance_sources(space.pk, date_range=date_range):
        if payer_ids is not None and row["payer_id"] not in payer_ids:
            continue
        if row.get("collected_amount"):
            collected.append(row)
        elif row.get("refunded_amount"):
            refunded.append(row)
    subjects = {row["payment_id"]: row for row in collected + refunded}
    from apps.payments.models import Payment

    payment_rows = Payment.objects.filter(makerspace=space, pk__in=subjects).values_list(
        "pk", "subject_type", "subject_id", "event_id_snapshot",
    )
    payments = {}
    snapshots = {}
    for pk, kind, subject_id, snapshot in payment_rows:
        payments[pk] = kind, subject_id
        snapshots[pk] = snapshot
    machine = _machine_types(space.pk, [sid for kind, sid in payments.values() if kind == "machine_service_request"])
    sessions = _session_types(space.pk, [sid for kind, sid in payments.values() if kind == "machine_session"])
    from apps.events.orders_finance import subject_event_ids
    event_money = subject_event_ids(
        (subject for pk, subject in payments.items() if snapshots[pk] is None), makerspace_id=space.pk,
    )
    for row, column, amount_key in [*((r, "income", "collected_amount") for r in collected),
                                    *((r, "refunds", "refunded_amount") for r in refunded)]:
        subject_type, subject_id = payments.get(row["payment_id"], (row["subject_type"], None))
        method = row.get("method", "") or ""
        yield MoneyRow(
            at=row["date"], column=column, domain=PAYMENT_DOMAINS.get(subject_type, "general"),
            currency=row["currency"], amount=Decimal(row[amount_key]),
            machine_type_id=(machine.get(subject_id) if subject_type == "machine_service_request"
                             else sessions.get(subject_id) if subject_type == "machine_session" else None),
            event_id=snapshots.get(row["payment_id"]) or event_money.get((subject_type, subject_id)),
            category=subject_type, account=_account(method),
            provider=method if row["row_kind"] in ("online_settlement", "refund") and method in ONLINE_PAYMENT_PROVIDERS else "",
            method=method, subject_type=subject_type, row_id=f"{row['row_kind']}:{row['row_id']}",
            subject_id=subject_id)
    # A payout has an owner member, so a unit's own are counted; expenses and other receipts have none.
    if payer_ids is None:
        yield from _ledger_rows(space, date_range)
    yield from _payout_rows(space, date_range, owner_ids=payer_ids)


def _ledger_rows(space, date_range):
    from apps.makerspaces.local_time import local_wall_to_utc, to_local
    from apps.operations.reports_finance_sources import finance_window, in_window
    from apps.payments.models_ledger_entries import LedgerEntry

    bounds = finance_window(space, date_range)
    # A cash hand-over (parity O-B3) moves money between people; it is neither income nor spending.
    live = LedgerEntry.objects.filter(makerspace=space, voided_at__isnull=True).exclude(source_kind="cash_handover")
    # Narrow in SQL on the indexed (makerspace, entry_date) pair, a day of slack each side for the zone offset; the
    # exact instant test below stays authoritative. Cost follows the window, not the whole history (REVIEW-984).
    start, end = bounds
    if start is not None:
        first = to_local(space, start).date()
        live = live.filter(entry_date__gte=first - timedelta(days=1) if first > date.min else first)
    if end is not None:
        last = to_local(space, end).date()
        live = live.filter(entry_date__lte=last + timedelta(days=1) if last < date.max else last)
    for entry in live.iterator(chunk_size=1000):
        at = local_wall_to_utc(space, datetime.combine(entry.entry_date, time.min))
        if not in_window(at, bounds):
            continue
        yield MoneyRow(at=at, column="other_income" if entry.kind == "receipt" else "expenses",
                       domain=entry.domain, currency=entry.currency, amount=entry.amount,
                       machine_type_id=entry.machine_type_id, event_id=entry.event_id or entry.event_id_snapshot, category=entry.category,
                       account=entry.account, method=entry.method, row_id=f"ledger:{entry.pk}",
                       source_kind=entry.source_kind)


def _payout_rows(space, date_range, *, owner_ids=None):
    from apps.operations.reports_finance_sources import finance_window, in_window
    from apps.payments.event_payouts.payout_models import EventPayoutEntry
    from apps.payments.money import minor_unit_exponent

    bounds = finance_window(space, date_range)
    rows = EventPayoutEntry.objects.filter(obligation__makerspace=space, is_void=False, amended_by__isnull=True)
    if owner_ids is not None:
        rows = rows.filter(obligation__owner_member_id__in=owner_ids)
    if bounds[0] is not None:
        rows = rows.filter(paid_at__gte=bounds[0])
    if bounds[1] is not None:
        rows = rows.filter(paid_at__lt=bounds[1])
    for entry in rows.select_related("obligation").iterator(chunk_size=1000):
        if not in_window(entry.paid_at, bounds):
            continue
        amount = Decimal(entry.amount_minor).scaleb(-minor_unit_exponent(entry.currency))
        yield MoneyRow(at=entry.paid_at, column="payouts", domain="events", currency=entry.currency.lower(),
                       amount=amount, event_id=entry.obligation.event_id or entry.obligation.event_id_snapshot, category="reimbursement",
                       account=_account(entry.method), method=entry.method, row_id=f"payout:{entry.pk}",
                       source_kind="payments.event_payout")
