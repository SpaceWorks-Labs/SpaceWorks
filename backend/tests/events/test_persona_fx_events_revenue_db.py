"""persona-fx-events-r2 F2: event revenue on real rows (needs PostgreSQL).

One paid ticket order with a promo code and one 4-date series pass in space A, a pass in space B: the report puts
the order on its event with its discount, the pass as four equal shares (remainder on the first) and nothing from
B. Cancelling occurrence 3 and approving its due refund puts the refund on occurrence 3 only, in the report and
in the per-event finance rows. A paid entry fee and a paid team fee appear on their hackathon event.
"""

from collections import defaultdict
from datetime import time, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.events import services, services_series
from apps.events.models import EventOrder, EventPassType
from apps.events.promos import create_promo
from apps.events.services_series_lifecycle import publish_series
from apps.operations.reports_event_revenue import build_event_revenue
from apps.payments.models import Payment, Refund, RefundCase
from apps.payments.reports_finance_ledger import event_finance
from apps.payments.services_refund_decisions import approve_case
from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import l6_space, make_staff, order_payment, place, settle_offline, ticketed_event, verified
from tests.payments.refund_case_helpers import receipt

pytestmark = pytest.mark.django_db
D = Decimal


def _pass(space, staff, buyer_name, capture, *, amount, refund=0):
    series, _occurrences = services_series.create_series(
        makerspace=space, actor=staff, title="Four Tuesdays", description="", location="",
        registration_audience="accounts", recurrence_timezone="UTC",
        dtstart_local_date=(timezone.now() + timedelta(days=2)).date(), dtstart_local_time=time(10),
        recurrence_rule="FREQ=DAILY;COUNT=4", duration_minutes=60, is_public=True)
    publish_series(series, actor=staff)
    pass_type = EventPassType.objects.create(makerspace=space, series=series, name="All four", amount=D(amount),
                                             occurrence_refund_amount=D(refund))
    url = reverse("member-series-passes", kwargs={"makerspace_id": space.pk, "series_id": series.pk})
    response = client_for(verified(buyer_name)).post(url, {"pass_type_id": pass_type.pk}, format="json")
    assert response.status_code == 201, response.data
    order = EventOrder.objects.get(makerspace=space, kind=EventOrder.Kind.PASS)
    with capture(execute=True):
        settle_offline(order_payment(order), staff)
    return order, [int(pk) for pk in order.pricing_snapshot["occurrences"]]


def _by_event(space):
    totals = defaultdict(lambda: defaultdict(D))
    for row in build_event_revenue(space.pk).records:
        for field in ("charged_amount", "promo_discount_amount", "collected_amount", "refunded_amount"):
            totals[row["event_id"]][field] += D(row[field])
    return totals


def test_order_discount_and_pass_shares_stay_in_their_own_space(django_capture_on_commit_callbacks):
    space, event, staff, ticket = ticketed_event(l6_space("rev-a"), amount=20)
    _promo, code = create_promo(event, actor=staff, percent_off=25, max_uses=5)
    assert place(verified("rev-a-buyer"), event, [{"ticket_type_id": ticket.pk, "quantity": 1}],
                 promo_code=code).status_code == 201
    order = EventOrder.objects.get(event=event)
    assert order.discount_total == D("5.00") and order.total == D("15.00")
    with django_capture_on_commit_callbacks(execute=True):
        settle_offline(order_payment(order), staff)
    _pass_order, dates = _pass(space, staff, "rev-a-pass", django_capture_on_commit_callbacks, amount="30.01")
    other = l6_space("rev-b")
    _other_order, other_dates = _pass(other, make_staff(other), "rev-b-pass", django_capture_on_commit_callbacks,
                                      amount="99.00")

    totals = _by_event(space)
    assert totals[event.pk]["charged_amount"] == D("15.00")
    assert totals[event.pk]["promo_discount_amount"] == D("5.00")
    assert totals[event.pk]["collected_amount"] == D("15.00")
    assert [totals[e]["collected_amount"] for e in dates] == [D("7.51"), D("7.50"), D("7.50"), D("7.50")]
    assert [totals[e]["charged_amount"] for e in dates] == [D("7.51"), D("7.50"), D("7.50"), D("7.50")]
    assert set(totals) == {event.pk, *dates}  # nothing from space B
    assert sum(t["collected_amount"] for t in totals.values()) == D("45.01")
    assert set(_by_event(other)) == set(other_dates)


def test_a_cancelled_occurrence_refund_lands_on_that_occurrence_only(django_capture_on_commit_callbacks):
    space = l6_space("rev-cancel")
    staff = make_staff(space)
    order, dates = _pass(space, staff, "rev-cancel-buyer", django_capture_on_commit_callbacks, amount="40.00",
                         refund="8.00")
    third = dates[2]
    from apps.events.models import Event
    with django_capture_on_commit_callbacks(execute=True):
        services.cancel(Event.objects.get(pk=third), actor=staff)
    payment = order_payment(order)
    case = RefundCase.objects.get(payment=payment)
    assert case.due_amount == D("8.00") and order.dues.get().event_id == third
    with django_capture_on_commit_callbacks(execute=True):
        approve_case(case, actor=staff, receipt=receipt())
    assert Refund.objects.get(payment=payment).status == Refund.Status.SUCCEEDED

    totals = _by_event(space)
    assert [totals[e]["refunded_amount"] for e in dates] == [D("0"), D("0"), D("8.00"), D("0")]
    assert [totals[e]["collected_amount"] for e in dates] == [D("10.00")] * 4

    finance = {row["event_id"]: row for row in event_finance(space)}
    assert [finance[e]["refunds"] for e in dates] == [D("0"), D("0"), D("8.00"), D("0")]
    assert [finance[e]["income"] for e in dates] == [D("10.00")] * 4


def test_paid_entry_and_team_fees_appear_on_their_hackathon_event(settings, monkeypatch):
    from tests.hackmoney_local.helpers import enable, paid_fee, projects, team_charge
    from tests.events.pairwise_helpers import pairwise_world
    world = pairwise_world(settings, monkeypatch, projects=2, judges=1, enabled=False)
    enable(world, "charges.enabled", "charges.events")
    first, second = projects(world)
    fee = paid_fee(world, first, amount="5.00")
    team = team_charge(world, second.team, amount="15.00")
    assert {fee.subject_type, team.subject_type} == {Payment.SubjectType.SUBMISSION_FEE,
                                                      Payment.SubjectType.TEAM_REGISTRATION}

    totals = _by_event(world.space)
    assert set(totals) == {world.event.pk}
    assert totals[world.event.pk]["charged_amount"] == D("20.00")
    assert totals[world.event.pk]["collected_amount"] == D("20.00")


# --- r3 F2: forged cross-tenant references. Payment.subject_id is polymorphic and pass snapshots and dues carry raw
# ids, so the tenant filters in `_subjects` (`EventOrder ... makerspace=space`, `HackathonSubmission/Team ...
# event__makerspace=space`), `pass_occurrences` (`Event ... makerspace=space`) and `pinned_refunds`
# (`event__makerspace=space`) are the only guard. Each forgery below reaches one of them; deleting any one filter puts
# an event of space B into space A's report. The L6 triggers freeze `EventOrder.pricing_snapshot` and a due's
# `event` once written, so the forged rows are INSERTED, as an import or a hand-written row would be. The charges go
# in through `Payment.objects.bulk_create`: `Payment.save` runs `full_clean`, which refuses a foreign subject (and a
# member who is not the payer) at write time, while an import, a bulk insert or a row older than that validation
# skips it, and `payments_payment` has no INSERT trigger. `event_id_snapshot` stays None, as on such a row.

def _space_with_everything(slug, capture, index):
    from tests.events.pairwise_helpers import PairwisePorts, _project
    from tests.events.ticketing_helpers import open_event
    from tests.hackmoney_local.helpers import paid_fee
    from apps.events.submissions.models_projects import HackathonSubmission
    space, event, staff, ticket = ticketed_event(l6_space(slug), amount=20)
    assert place(verified(f"{slug}-buyer"), event, [{"ticket_type_id": ticket.pk, "quantity": 1}]).status_code == 201
    order = EventOrder.objects.get(event=event)
    with capture(execute=True):
        settle_offline(order_payment(order), staff)
    pass_order, dates = _pass(space, staff, f"{slug}-pass", capture, amount="40.00", refund="8.00")
    hackathon = open_event(space)
    _project(hackathon, PairwisePorts(), index)
    submission = HackathonSubmission.objects.select_related("team__leader").get(event=hackathon)
    paid_fee(SimpleNamespace(event=hackathon), submission, amount="5.00")
    return SimpleNamespace(space=space, staff=staff, event=event, order=order, pass_order=pass_order, dates=dates,
                           hackathon=hackathon, submission=submission, currency=order_payment(order).currency,
                           event_ids={event.pk, *dates, hackathon.pk})


def _paid_forgery(space, staff, subject_type, subject_id, amount, currency, member=None):
    Payment.objects.bulk_create([Payment(
        makerspace=space, subject_type=subject_type, subject_id=subject_id,
        member=member or verified(f"forger-{subject_type}-{subject_id}"), amount=D(amount), currency=currency,
        created_by=staff, status=Payment.Status.PAID_OFFLINE)])
    return Payment.objects.get(makerspace=space, subject_type=subject_type, subject_id=subject_id)


def test_forged_cross_tenant_references_never_put_another_spaces_event_in_the_report(
        django_capture_on_commit_callbacks):
    from apps.events.models import Event, EventOrderDue
    capture = django_capture_on_commit_callbacks
    a, b = _space_with_everything("rev-forge-a", capture, 0), _space_with_everything("rev-forge-b", capture, 1)
    third = a.dates[2]
    with capture(execute=True):
        services.cancel(Event.objects.get(pk=third), actor=a.staff)
    case = RefundCase.objects.get(payment=order_payment(a.pass_order))
    with capture(execute=True):
        approve_case(case, actor=a.staff, receipt=receipt())
    clean = _by_event(a.space)
    assert set(clean) == a.event_ids
    assert [clean[e]["refunded_amount"] for e in a.dates] == [D("0"), D("0"), D("8.00"), D("0")]  # pinned to date 3

    # (a) a paid charge of A whose polymorphic subject is B's ticket order; (b) one naming B's hackathon entry.
    _paid_forgery(a.space, a.staff, Payment.SubjectType.EVENT_ORDER, b.order.pk, "30.00", a.currency)
    _paid_forgery(a.space, a.staff, Payment.SubjectType.SUBMISSION_FEE, b.submission.pk, "70.00", a.currency)
    # (c) a paid pass order of A whose snapshot names A's four dates and one of B's.
    forged_pass = EventOrder.objects.create(
        makerspace=a.space, series_id=a.pass_order.series_id, buyer=verified("rev-forge-pass"),
        kind=EventOrder.Kind.PASS, status=EventOrder.Status.PAID, currency=a.currency, subtotal=D("50.00"),
        total=D("50.00"), pricing_snapshot={"occurrences": [*a.dates, b.dates[0]]})
    _paid_forgery(a.space, a.staff, Payment.SubjectType.EVENT_ORDER, forged_pass.pk, "50.00", a.currency,
                  member=forged_pass.buyer)
    # r4 F3: the helper reads B's own charge, not A's newer forgery naming the same order pk.
    assert order_payment(b.order).makerspace_id == b.space.pk
    # (d) the due behind A's approved refund now names one of B's events.
    due = a.pass_order.dues.get()
    assert due.event_id == third and due.refund_case_id == case.pk
    fields = {name: getattr(due, name) for name in (
        "makerspace_id", "order_id", "kind", "seat_id", "amount", "refund_case_id", "created_by_id")}
    due.delete()
    EventOrderDue.objects.create(**fields, event_id=b.dates[1])

    foreign = {b.event.pk, *b.dates, b.hackathon.pk}
    totals = _by_event(a.space)
    finance = {row["event_id"]: row for row in event_finance(a.space)}
    assert set(totals) == set(finance) == a.event_ids and not foreign & set(totals)
    # (a) and (b) contribute nothing: A's own money only (20 ticket + 40 pass + 50 forged-own pass + 5 fee).
    assert sum(t["collected_amount"] for t in totals.values()) == D("115.00")
    assert sum(t["charged_amount"] for t in totals.values()) == D("115.00")
    assert sum(row["income"] for row in finance.values()) == D("115.00")
    # (c) A's pass money stays on A's four dates: 10.00 of the real pass and 12.50 of the forged one each.
    assert [totals[e]["collected_amount"] for e in a.dates] == [D("22.50")] * 4
    assert [finance[e]["income"] for e in a.dates] == [D("22.50")] * 4
    # (d) the refund no longer has an own-space due to follow, so it falls back to an even split over A's dates.
    assert [totals[e]["refunded_amount"] for e in a.dates] == [D("2.00")] * 4
    assert [finance[e]["refunds"] for e in a.dates] == [D("2.00")] * 4
    assert totals[a.event.pk]["collected_amount"] == D("20.00")
    assert totals[a.hackathon.pk]["collected_amount"] == D("5.00")
    # B's own report is untouched by A's forgeries.
    assert set(_by_event(b.space)) == {b.event.pk, *b.dates, b.hackathon.pk}
