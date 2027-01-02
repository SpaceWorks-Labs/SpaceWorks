"""Host-owned event ledger activity; discounts are attributed once to the charge."""

from decimal import Decimal

from apps.events.models import EventRegistration
from apps.payments.event_pass_attribution import allocate, pinned_refunds, split_evenly
from apps.payments.models import Payment
from .reports_de_common import source_spaces as report_spaces
from .report_fields_de import REVENUE_FIELDS
from .reports_de_common import period_at, result
from .reports_finance_sources import finance_sources

MONEY_FIELDS = ("charged_amount", "promo_discount_amount", "collected_amount", "refunded_amount", "outstanding_amount")
#: The event income the report reads, one SQL-filtered `finance_sources` pass each. Deposits are held money, not
#: income, and venue fees belong to the venue, not the event (`event_linked_finance_totals`).
SUBJECT_TYPES = (Payment.SubjectType.EVENT_REGISTRATION, Payment.SubjectType.EVENT_ORDER,
                 Payment.SubjectType.SUBMISSION_FEE, Payment.SubjectType.TEAM_REGISTRATION)


def _subjects(space):
    """`{payment_id: [(event_id, discount), ...]}`: registrations, ticket and pass orders, entry and team fees.

    A pass order maps to every occurrence it covers (one entry each, in snapshot order) and its discount is split
    evenly over them like its money (`payments.event_pass_attribution`). Payment.subject_id is polymorphic, so BOTH
    the type and the host tenant are constrained before joining; collaborator provenance is not ownership.
    """
    from apps.events.models import EventOrder, HackathonSubmission, HackathonTeam
    from apps.payments.event_pass_attribution import pass_occurrences
    payments = Payment.objects.filter(makerspace=space, subject_type__in=SUBJECT_TYPES)

    def charged(kind):
        return payments.filter(subject_type=kind).values("subject_id")

    owned = {(Payment.SubjectType.EVENT_REGISTRATION, pk): [(event_id, discount)] for pk, event_id, discount in
             EventRegistration.objects.filter(event__makerspace=space, pk__in=charged(
                 Payment.SubjectType.EVENT_REGISTRATION)).values_list("pk", "event_id", "discount_amount")}
    orders = list(EventOrder.objects.filter(makerspace=space, pk__in=charged(Payment.SubjectType.EVENT_ORDER))
                  .values_list("pk", "event_id", "discount_total", "currency"))
    passes = pass_occurrences(space, [pk for pk, event_id, _discount, _currency in orders if event_id is None])
    for pk, event_id, discount, currency in orders:
        events = [event_id] if event_id else passes.get(pk) or []
        if events:
            owned[(Payment.SubjectType.EVENT_ORDER, pk)] = list(zip(events, split_evenly(discount, currency,
                                                                                          len(events))))
    for kind, model in ((Payment.SubjectType.SUBMISSION_FEE, HackathonSubmission),
                        (Payment.SubjectType.TEAM_REGISTRATION, HackathonTeam)):
        owned.update({(kind, pk): [(event_id, Decimal(0))] for pk, event_id in model.objects.filter(
            event__makerspace=space, pk__in=charged(kind)).values_list("pk", "event_id")})
    return {pk: owned[(kind, subject_id)] for pk, kind, subject_id in
            payments.values_list("pk", "subject_type", "subject_id") if (kind, subject_id) in owned}


def _shares(source, targets, pinned):
    """`[(event_id, discount, {source field: share}), ...]` for one ledger row over its target events.

    A succeeded refund of a pass goes first to the occurrences its refund case's dues name; everything else is
    split evenly, the remainder on the first target.
    """
    currency = source["currency"]
    if source["row_kind"] == "refund":
        events = [event_id for event_id, _discount in targets]
        return [(event_id, Decimal(0), {"refunded_amount": share}) for event_id, share in allocate(
            source.get("refunded_amount", 0), currency, events, pinned.get(source["row_id"], ()))]
    amounts = {name: split_evenly(source.get(name, 0), currency, len(targets))
               for name in ("amount", "collected_amount", "owed_amount")}
    return [(event_id, discount, {name: amounts[name][index] for name in amounts})
            for index, (event_id, discount) in enumerate(targets)]


def build_event_revenue(makerspace_id, *, limit=None, date_range=None, grain="day"):
    from apps.events.models import Event
    groups = {}
    for space in report_spaces(makerspace_id, "events"):
        subjects, pinned, first = _subjects(space), pinned_refunds(space), len(groups)
        for subject_type in SUBJECT_TYPES:
            for _, source in finance_sources(space.pk, date_range=date_range, subject_type=subject_type):
                targets = subjects.get(source["payment_id"])
                if targets is None or not source["effective"]:
                    continue
                if source["row_kind"] == "refund" and source.get("refund_status") != "succeeded":
                    continue
                period = period_at(source["date"], grain, space)
                for event_id, discount, shares in _shares(source, targets, pinned):
                    key = (space.pk, period, source["currency"], event_id)
                    target = groups.setdefault(key, dict(
                        makerspace_id=space.pk, period=period, currency=source["currency"], event_id=event_id,
                        title="", charge_count=0, **{field: Decimal(0) for field in MONEY_FIELDS}))
                    if source["row_kind"] == "charge":
                        target["charge_count"] += 1
                        target["charged_amount"] += shares["amount"]
                        target["promo_discount_amount"] += discount
                    target["collected_amount"] += shares.get("collected_amount", 0)
                    target["refunded_amount"] += shares.get("refunded_amount", 0)
                    target["outstanding_amount"] += shares.get("owed_amount", 0)
        added = list(groups.values())[first:]
        titles = dict(Event.objects.filter(makerspace=space, pk__in={row["event_id"] for row in added})
                      .values_list("pk", "title"))
        for row in added:
            row["title"] = titles.get(row["event_id"], "")
    records = []
    for key in sorted(groups):
        row = groups[key]
        row["net_amount"] = row["collected_amount"] - row["refunded_amount"]
        records.append(row)
    return result(REVENUE_FIELDS, records, makerspace_id, limit, meta={
        "basis": "Host-owned event ledger; discounts recorded once per charge, partitioned by currency; series passes "
                 "split evenly over their own occurrences, a refund for a cancelled occurrence going to that occurrence",
        "money_dates": "Charge creation; manual received/refunded dates; online settled timestamp",
        "legacy_dates": "Payment updated timestamp for undocumented historical settlements",
        "owed": "Currently pending debt by charge creation, not historical balances",
        "limitations": "Free registrations without a linked charge have no frozen ledger currency and are omitted; "
                       "event deposits are held money, not income, and are left out",
    })
