"""The state each generated-object route needs before its HOME control can succeed.

The generic factory builds rows, not a state (a revoked card, an unpaid ticket, an ended shift). These seeds give the
local subject that state, mostly through the role matrix's writers, so the foreign and missing probes really run.
"""
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from django.utils import timezone

from tests.census.adapters.d07_payout_native import PAYOUT_WRITES


@dataclass
class State:
    bindings: dict = field(default_factory=dict)
    values: dict = field(default_factory=dict)
    finish: object = None  # body adjustments that must read the state prepare() leaves behind


#: Sensitive reads a native device grant never gets (decision 226g). The HOME request is that refusal; the foreign and
#: missing probes still run and must stay identical.
SESSION_ONLY = frozenset({"admin-event-registration-private-answers", "admin-membership-request-private-answers",
                          "events-programme-admin-prize-claim-reveal"})


def session_refused(op, transport):
    return transport == "native" and (op.bare_name in SESSION_ONLY or (op.bare_name, op.method) in PAYOUT_WRITES)


def seed(op, world):
    builder = BUILDERS.get(op.bare_name)
    return builder(world) if builder else State()


def _admitted(world):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    return boundary_tenant_write(world.space.pk)


def _local(model, world):
    from tests.census.adapters.d07_models import local_row
    return local_row(model, world)


def _update(world, row, **values):
    with _admitted(world):
        type(row)._base_manager.filter(pk=row.pk).update(**values)


def _asset_library(world):
    from apps.card_designs.models import CardDesignAsset
    _update(world, _local(CardDesignAsset, world), ready=True, kind="background")
    return State()


def _holders(world):
    from apps.card_designs.models import CardDesign
    from apps.makerspaces.models import MemberCard
    _update(world, _local(CardDesign, world), domain="member_cards")
    _local(MemberCard, world)
    return State()


def _restore(world):
    def finish(prepared):
        from apps.card_designs.models import CardDesign
        prepared.body["revision"] = CardDesign.objects.get(pk=prepared.bindings["pk"]).revision
    return State(finish=finish)


def _reissue(world):
    from apps.card_designs import designs, resolution
    from apps.events import id_cards
    from apps.events.models import EventIdCard
    from tests.census.adapters.d07_sweep_batch05_events import event, participant
    with _admitted(world):
        target = event(world, running=True)
        registration = participant(target)
        design, _created = resolution.get_or_create(world.space, "event_card", actor=world.actor, event=target)
        designs.publish(world.actor, design)
        id_cards.reconcile_event(target.pk, actor=world.actor)
        card = EventIdCard.objects.get(event=target, registration=registration)
        id_cards.revoke(world.actor, card, "D07 card withdrawn")
    return State(bindings={"pk": card.pk})


def _give_back(world):
    from django.test import TestCase

    from apps.events.models_orders import EventOrder
    from tests.events.orders_helpers import L6_FEATURES, order_payment, place, settle_offline, ticketed_event, verified
    world.space.enabled_features = sorted(set(world.space.enabled_features) | set(L6_FEATURES)
                                          | {"charges.enabled", "charges.events"})
    with _admitted(world):
        world.space.save(update_fields=["enabled_features"])
        _space, event, staff, ticket = ticketed_event(world.space, amount=10)
        buyer = verified(f"d07-buyer-{uuid4().hex[:10]}")
    response = place(buyer, event, [{"ticket_type_id": ticket.pk, "quantity": 2}],
                     attendees=[f"d07-friend-{uuid4().hex[:10]}@example.test"])
    assert response.status_code == 201, response.data
    order = EventOrder.objects.get(event=event)
    with TestCase.captureOnCommitCallbacks(execute=True):  # the order is seated after the payment commits
        settle_offline(order_payment(order), staff)
    return State(bindings={"pk": order.pk, "seat_id": order.seats.get(buyer_seat=False).pk})


def _collect_payment(world):
    from tests.census.adapters.d07_sweep_batch06_events import registration_command
    with _admitted(world):
        bindings = registration_command(world, "admin-event-registration-collect-payment")[0]
    return State(bindings=dict(bindings))


def _requote(world):
    from tests.census.adapters.d07_sweep_batch05_events import event, participant
    with _admitted(world):
        registration = participant(event(world, running=True), status="waitlisted")
    from apps.events.quote_currency import space_currency
    other = "USD" if space_currency(world.space) != "USD" else "INR"
    _update(world, registration, quoted_amount=Decimal("15.00"), quoted_currency=other)
    return State(bindings={"pk": registration.pk}, values={"amount": "15.00"})


def _close_failed(world):
    from tests.census.adapters.d07_sweep_batch06_events import member
    from tests.census.adapters.d07_sweep_batch08_jobs import make_job, new_machine
    with _admitted(world):
        job = make_job(world, new_machine(world), member(world, "machine-job"), state="in_progress")
    _update(world, job, status="failed", failure_outcome="staff_decide")
    return State(bindings={"pk": job.pk})


def _erasure(world):
    from apps.makerspaces import membership_erasure
    from tests.census.adapters.d07_sweep_batch10_memberships import new_member
    with _admitted(world):
        member = new_member(world)
        requested = membership_erasure.request_erasure(member.user, member)
    return State(bindings={"pk": requested.pk}, values={"note": "D07 approved"})


def _receipt(world):
    return State(values={"email": "d07-receipt@example.test", "confirm_other_address": True})


def _room_outages(world):
    from apps.maintenance.models import RoomOutage
    _local(RoomOutage, world)
    return State()


def _volunteer_decide(world):
    from apps.makerspaces.models_volunteer import VolunteerHourEntry
    from tests.census.inv_lane_a_01_D07 import _other_member
    member = _other_member(world)  # nobody approves their own hours
    with _admitted(world):
        row = VolunteerHourEntry.objects.create(makerspace=world.space, member=member, minutes=60,
                                                worked_on=timezone.localdate(), submitted_by=member)
    return State(bindings={"entry_id": row.pk})


def _no_show(world):
    from apps.events.contributions.models_shifts import EventShift
    from tests.census.adapters.d07_sweep_batch17_contributions import shift_control
    with _admitted(world):
        bindings, _body, _query, signup = shift_control(("shift-signup-check-in", "POST"), world)
    now = timezone.now()
    _update(world, EventShift.objects.get(pk=signup.shift_id), starts_at=now - timedelta(minutes=90),
            ends_at=now - timedelta(minutes=30), signup_deadline=now - timedelta(minutes=91))

    def finish(prepared):
        prepared.body.pop("occurred_at", None)
        prepared.body.update(expected_version=signup.version, reason="D07 absent")
    return State(bindings=dict(bindings), finish=finish)


def _display_players(world):
    """A screen shows on a player only once it has its link."""
    from apps.presence.display_pairing import rotate_link
    from apps.presence.models_display import DisplayScreen
    screen = _local(DisplayScreen, world)
    with _admitted(world):
        rotate_link(world.actor, world.space, screen.pk)
    return State(bindings={"pk": screen.pk})


def _project_invite(world):
    """Another member's project that invites the caller: only the invited person can answer the invitation."""
    from apps.makerspaces.account_profile import account_profile_for
    from apps.makerspaces.models_account_profile import AccountProject
    from apps.makerspaces.models_showcase import ProjectInvite
    from tests.census.inv_lane_a_01_D07 import _other_member
    owner = _other_member(world)
    with _admitted(world):
        project = AccountProject.objects.create(profile=account_profile_for(owner), title="D07 shared project")
        ProjectInvite.objects.create(project=project, user=world.actor, invited_by=owner)
    return State(bindings={"pk": project.pk})


def environment(op, settings):
    """The deployment settings a display link needs: the public address and the key its secret is stored with."""
    if op.bare_name == "admin-presence-display-players":
        from cryptography.fernet import Fernet
        settings.PUBLIC_APP_BASE_URL = "https://display.example.test"
        settings.API_CLIENT_ENC_KEY = settings.API_CLIENT_ENC_KEY or Fernet.generate_key().decode()


def _take_over(world):
    from apps.operations.models import ReportSchedule
    from apps.operations.report_registry import REPORT_REGISTRY
    from apps.payments.payout_session import is_payout_report
    key = next(key for key, definition in sorted(REPORT_REGISTRY.items()) if not is_payout_report(definition))
    _update(world, _local(ReportSchedule, world), report_key=key)
    return State()


BUILDERS = {
    "admin-card-design-asset-library": _asset_library,
    "admin-card-design-holders": _holders,
    "admin-card-design-restore": _restore,
    "admin-event-id-card-reissue": _reissue,
    "admin-event-order-seat-give-back": _give_back,
    "admin-event-registration-collect-payment": _collect_payment,
    "admin-event-registration-requote": _requote,
    "admin-machine-service-request-close-failed": _close_failed,
    "admin-membership-erasure-approve": _erasure,
    "admin-presence-display-players": _display_players,
    "admin-room-outages": _room_outages,
    "admin-volunteer-hours-decide": _volunteer_decide,
    "admin-shop-order-receipt": _receipt,
    "events-programme-admin-shift-signup-no-show": _no_show,
    "member-project-invite": _project_invite,
    "report-schedule-take-over": _take_over,
}
