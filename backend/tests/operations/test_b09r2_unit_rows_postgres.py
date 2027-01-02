"""backend-B09-r2 F9, F12, F13: each narrowed total, hub source and machine report has one row per unit (PostgreSQL).

Every assertion compares the unit-limited lead with the unrestricted manager over the same rows, so it fails
when that builder's or source's narrowing is removed.
"""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.events.contributions.models_roles import EventRoleAssignment
from apps.events.models import Event, EventRegistration
from apps.events.models_machine_use import MachineEventLink
from apps.machines.models import (Machine, MachineServiceRequest, MachineSession, MachineType, MachineUsageEntry,
                                  ServiceQueue)
from apps.machines.models_certifications import CertificationGrant, CertificationType
from apps.makerspaces.models import VolunteerHourEntry
from apps.operations import reports_completeness_ops, reports_machine_event, reports_machine_sessions
from apps.operations.reports_finance import build_cash_book, build_payments_ledger, build_revenue_over_time
from apps.operations.reports_machine_usage_v2 import build_machine_usage_members
from apps.operations.reports_money_methods import build_money_methods
from apps.operations.reports_payments import build_payment_reconciliation
from apps.operations.reports_payments_ageing import build_payments_ageing
from apps.operations.reports_refunds import build_refunds
from apps.operations.requests_hub import sources_events, sources_people, sources_programme, sources_work
from apps.payments.models import Payment, Refund
from apps.payments.reconciliation import mark_offline, waive
from apps.payments.services_refunds_offline import record_offline_refund
from tests.operations.test_b10_unit_scope_postgres import _open_everything
from tests.admin_api.test_member_scope_b15 import World
from tests.return_helpers import settlement_details

pytestmark = pytest.mark.django_db(transaction=True)

# Every figure of the other unit is at least this, and everything of the lead's unit adds up to far less.
OTHER_UNIT = Decimal("10000")


def _world(slug):
    world = World(slug)
    _open_everything(world.space)
    return world


def _charge(world, membership, number, amount, status="pending"):
    payment = Payment.objects.create(
        makerspace=world.space, member=membership.user, subject_type=Payment.SubjectType.MAKERSPACE_MEMBERSHIP,
        subject_id=membership.pk, amount=Decimal(amount), currency="inr", status=Payment.Status.PENDING,
        created_by=world.boss)
    if status != "pending":
        Payment.objects.filter(pk=payment.pk).update(status=status, stripe_payment_intent_id=f"pi_b09r2_{number}")
        payment.refresh_from_db()
    return payment


def _money(world, membership, base, amounts):
    offline, refunded, online, failed, waived, owed = amounts
    cash = _charge(world, membership, base + 1, offline)
    mark_offline(cash, world.boss, settlement_details(received_at=timezone.now()))
    cash.refresh_from_db()
    record_offline_refund(cash, amount=refunded, reason="Returned", actor=world.boss,
                          receipt={"method": "cash", "reference": "", "refunded_at": timezone.now()})
    paid = _charge(world, membership, base + 2, online, status=Payment.Status.PAID_ONLINE)
    Refund.objects.create(payment=paid, amount=Decimal(failed), currency="inr", provider="stripe", status="failed",
                          created_by=world.boss)
    waive(_charge(world, membership, base + 3, waived), world.boss)
    _charge(world, membership, base + 4, owed)


def _figures(result):
    return [value for row in result.records for value in row.values() if isinstance(value, Decimal)]


def _total(result, field):
    return sum((row.get(field) or 0 for row in result.records), Decimal(0))


def test_every_finance_total_holds_only_the_leads_members_money():
    world = _world("b09r2-money")
    _money(world, world.near, 100, ("100.00", "4.00", "20.00", "2.00", "8.00", "1.00"))
    _money(world, world.far, 200, ("30000.00", "11000.00", "50000.00", "12000.00", "70000.00", "90000.00"))
    expected = {
        build_revenue_over_time: {"collected_amount": "120.00", "refunded_amount": "4.00", "waived_amount": "8.00",
                                  "owed_amount": "1.00"},
        build_cash_book: {"collected_amount": "100.00", "refunded_amount": "4.00"},
        build_payments_ledger: {"collected_amount": "120.00", "refunded_amount": "4.00", "owed_amount": "1.00"},
        build_money_methods: {"collected": "120.00"},
        build_refunds: {"refunded": "4.00"},
        build_payment_reconciliation: {"amount_total": "129.00", "refunded_amount": "4.00", "outstanding_amount": "1.00"},
        build_payments_ageing: {"outstanding_amount": "1.00"},
    }
    for builder, totals in expected.items():
        mine, everyone = (builder(world.space.pk, actor=actor) for actor in (world.lead, world.boss))
        assert all(value < OTHER_UNIT for value in _figures(mine)), builder.__name__
        assert any(value >= OTHER_UNIT for value in _figures(everyone)), builder.__name__
        for field, amount in totals.items():
            assert _total(mine, field) == Decimal(amount), (builder.__name__, field)


def test_each_requests_hub_source_holds_only_the_leads_members():
    world = _world("b09r2-hub")
    # A role application is listed only while its role is switched on.
    world.space.enabled_features = sorted({*world.space.enabled_features, "events.volunteering"})
    world.space.save(update_fields=["enabled_features"])
    space, now = world.space, timezone.now()
    event = Event.objects.create(makerspace=space, title="Workshop", status=Event.Status.PUBLISHED,
                                 starts_at=now + timedelta(days=1), ends_at=now + timedelta(days=1, hours=2))
    kind = MachineType.objects.create(makerspace=space, name="Cutter", slug="b09r2-cutter")
    queue = ServiceQueue.objects.create(makerspace=space, machine_type=kind, name="Cutting")
    for membership in (world.near, world.far):
        user = membership.user
        EventRegistration.objects.create(event=event, member=user, name=user.username, email=user.email,
                                         phone="123456789", status="pending_approval")
        EventRoleAssignment.objects.create(event=event, makerspace=space, member=user, role="volunteer",
                                           state="applied")
        VolunteerHourEntry.objects.create(makerspace=space, member=user, minutes=30, worked_on=timezone.localdate())
        for status in ("pending", "completed"):
            MachineServiceRequest.objects.create(makerspace=space, queue=queue, requester=user, member=user,
                                                 title=status, status=status)
    sources = (
        (sources_events._registrations, "member_id"), (sources_programme._role_applications, "member_id"),
        (sources_people._hours, "member_id"), (sources_work._manage_jobs, "requester_id"),
        (sources_work._collect_jobs, "requester_id"),
    )
    near, far = world.near.user_id, world.far.user_id
    for source, field in sources:
        mine = [getattr(row, field) for row in source(world.lead, space, now)]
        everyone = [getattr(row, field) for row in source(world.boss, space, now)]
        assert mine == [near], source.__name__
        assert sorted(everyone) == sorted([near, far]), source.__name__


def test_the_five_machine_reports_hold_only_the_leads_members():
    world = _world("b09r2-machines")
    space, now = world.space, timezone.now()
    event = Event.objects.create(makerspace=space, title="Build day", status=Event.Status.PUBLISHED,
                                 starts_at=now - timedelta(days=1), ends_at=now + timedelta(days=1))
    kind = MachineType.objects.create(makerspace=space, name="Printer", slug="b09r2-printer")
    machine = Machine.objects.create(makerspace=space, machine_type=kind, name="Printer one")
    certification = CertificationType.objects.create(makerspace=space, machine_type=kind, name="Basics")
    for number, (membership, hours) in enumerate(((world.near, "1.00"), (world.far, "5.00")), start=1):
        session = MachineSession.objects.create(
            makerspace=space, machine=machine, machine_type=kind, member=membership.user, source="staff",
            flagged=True, started_at=now - timedelta(hours=3 * number),
            ended_at=now - timedelta(hours=3 * number - 1), duration_minutes=60)
        MachineEventLink.objects.create(makerspace=space, event=event, machine_type=kind, session=session,
                                        source="manager")
        CertificationGrant.objects.create(certification_type=certification, membership=membership)
        MachineUsageEntry.objects.create(machine=machine, member=membership.user, hours=hours, started_at=now)

    def rows(actor):
        pk = space.pk
        return {
            "machine-sessions": reports_machine_sessions.build_machine_sessions(pk, actor=actor),
            "machine-session-flagged": reports_machine_sessions.build_machine_session_flagged(pk, actor=actor),
            "machine-usage-members": build_machine_usage_members(pk, actor=actor),
            "certification-holders": reports_completeness_ops.build_certification_holders(pk, actor=actor),
            "event-machine-use": reports_machine_event.build_event_machine_use(
                pk, subject_kind="event", subject_id=event.pk, actor=actor),
        }

    mine, everyone = rows(world.lead), rows(world.boss)
    for key in mine:
        assert len(mine[key].records) == 1 and len(everyone[key].records) == 2, key
        assert world.far.user.username not in str(mine[key].records), key
    for key, field in (("machine-sessions", "member_id"), ("machine-session-flagged", "member_id"),
                       ("machine-usage-members", "member_id"), ("event-machine-use", "person_id")):
        assert mine[key].records[0][field] == world.near.user_id, key
    assert _total(mine["machine-usage-members"], "hours") == Decimal("1.00")
