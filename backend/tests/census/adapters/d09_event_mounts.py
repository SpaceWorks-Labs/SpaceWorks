"""Prepare event mounts in autocommit before a domain writer takes its own locks."""
from uuid import uuid4


TICKET_CLAIM = "member-ticket-claim"
TRANSFER_ACCEPT = "member-ticket-transfer-accept"
BROADCASTS = {"admin-event-broadcast-cancel", "admin-event-broadcast-queue"}
FINANCE = {"admin-event-reimbursement-attendance-attest", "admin-event-reimbursement-claim-correct-decision",
           "admin-event-reimbursement-receipt-override", "admin-event-reimbursement-claim-review",
           "member-event-reimbursement-request-submit", "member-event-reimbursement-claim",
           "finance-event-payout-hold", "finance-event-payout-release-hold", "finance-event-payout-export",
           "member-event-payout-payee"}
BADGE_PRINT = "events-programme-admin-badge-print-create"
SPONSOR_DETAIL = "events-programme-admin-sponsors-detail"


def owns_event_mount(operation):
    name = operation.name.rsplit(":", 1)[-1]
    return ((name, operation.method) == (SPONSOR_DETAIL, "PATCH") or
            operation.method in {"POST", "PUT"} and name in BROADCASTS | FINANCE | {BADGE_PRINT, TICKET_CLAIM, TRANSFER_ACCEPT})


def event_mount_inputs(operation, world):
    from tests.census.adapters.d07_sweep_batch03_rows import broadcast_cancel
    from tests.census.adapters.d07_sweep_batch05_events import queue_campaign

    name = operation.name.rsplit(":", 1)[-1]
    event = world.objects["event"]
    if name == SPONSOR_DETAIL:
        from apps.events.contributions.sponsor_workflow import sponsors_for
        from tests.census.adapters.d02_contribution_world import contributions

        contributions(operation, world)
        sponsor = sponsors_for(event).get(pk=world.objects["sponsor"].pk)
        return {"pk": event.pk, "sponsor_id": sponsor.pk}, {
            "operation_id": str(uuid4()), "expected_version": sponsor.version, "label": "D09 updated sponsor",
        }
    if name == "admin-event-broadcast-cancel":
        # 1290 sweep: construct the queued v1 campaign through compose and queue before any caller lock;
        # backend/apps/events/services_broadcasts.py:41-47,81-116, backend/apps/events/views_broadcasts.py:77-92
        from unittest.mock import patch

        with patch("apps.events.services_broadcasts.enqueue") as enqueue:
            bindings = broadcast_cancel(world)
        campaign = world.objects["d07_cancel_campaign"]
        assert (campaign.event_id, campaign.status, campaign.render_schema_version) == (event.pk, "queued", 1)
        enqueue.assert_called_once_with("event_broadcast", campaign.pk)
        return bindings, {}
    if name == "admin-event-broadcast-queue":
        # 1290 sweep: the addressed v1 draft selects the empty queue decoder; backend/apps/events/views_broadcasts.py:77-92
        draft = queue_campaign(event, world.actor)
        assert (draft.event_id, draft.render_schema_version, draft.status) == (event.pk, 1, "draft")
        world.objects["d07_queue_campaign"] = draft
        return {"pk": event.pk, "campaign_id": draft.pk}, {}
    if name == BADGE_PRINT:
        # 1290 sweep: bind the real badge design revision and local registration;
        # backend/apps/events/certificates/views.py:61-72, backend/apps/events/certificates/badge_designs.py:41-69
        from tests.census.adapters.d02_family_f import _print_values, print_world

        print_world(world, operation, world.actor)
        assert world.objects["d02f_design"].event_id == event.pk
        bindings = {"pk": event.pk}
        return bindings, {"operation_id": str(uuid4()), **_print_values(world, operation, None, bindings)}
    if name == TICKET_CLAIM:
        return ticket_claim(world, event)
    if name == TRANSFER_ACCEPT:
        return transfer_accept(world)
    return finance_inputs(operation, world, name)


def transfer_accept(world):
    # The token of a real offer to the census actor's verified address;
    # backend/apps/events/transfers.py offer_transfer_once and accept.
    from datetime import timedelta
    from unittest.mock import patch
    from django.utils import timezone
    from apps.events import transfers
    from tests.census.adapters.d09_mounts import verified_actor
    from tests.events.checkin_helpers import make_event, make_member, register
    from tests.events.orders_helpers import settings_for

    actor = verified_actor(world)
    start = timezone.now() + timedelta(days=3)
    event = make_event(world.space, title="D09 transfer", starts_at=start)
    holder = make_member(world.space, username="d09-transfer-holder")
    registration = register(event, holder)
    settings_for(event, transfers_allowed=True, transfer_cutoff_hours=0)
    tokens = []
    with patch.object(transfers, "send_offer", lambda transfer, token: tokens.append(token)):
        transfers.offer_transfer(registration, actor=holder, to_email=actor.email)
    token, = tokens
    assert transfers.find_offer(token).registration_id == registration.pk
    return {"token": token}, {"custom_answers": {}}


def finance_inputs(operation, world, name):
    # 1290 sweep: build the addressed accepted award, claim or payout through its writers;
    # backend/apps/event_reimbursements/views_admin.py:79-125, backend/apps/event_reimbursements/views_member.py:35-86,
    # backend/apps/payments/event_payouts/views_finance.py:95-125, backend/apps/payments/event_payouts/views_member.py:41-54
    from tests.census.adapters.d02_family_hooks import run, run_first, values_override
    from tests.census.adapters.d07_sweep_batch02_rows import reimbursement_command
    from tests.census.inv_lane_c_02_D07 import unique_accounts

    with unique_accounts(world.space):
        if name == "admin-event-reimbursement-claim-review":
            # The dispatch serializer selects the recommendation branch used by D07.
            bindings, body = reimbursement_command(world, name)
            return bindings, {"operation_id": str(uuid4()), **body}
        if not run_first(operation, world):
            run(operation, world)
    bindings = {}
    if "<int:pk>" in operation.path:
        bindings["pk"] = world.objects["event"].pk
    if "<int:claim_id>" in operation.path:
        bindings["claim_id"] = world.objects["claim"].pk
    if "<uuid:obligation_id>" in operation.path:
        bindings["obligation_id"] = world.objects["obligation"].pk
    values = values_override(operation, None, world, bindings)
    return bindings, {"operation_id": str(uuid4()), **values}


def ticket_claim(world, event):
    # 1290 sweep: mint the claim token from a paid, unclaimed seat held for this verified attendee;
    # backend/apps/events/orders_attendees.py:63-93, backend/apps/events/orders_claims.py:52-76
    from decimal import Decimal
    from unittest.mock import patch
    from apps.events.models import EventOrderSeat
    from apps.events.orders_attendees import invite_token
    from apps.events.orders_claims import find_claim, require_claimant
    from apps.events.ticketing import create_ticket
    from tests.events.checkin_helpers import make_member
    from tests.events.orders_helpers import place

    # The claimant must hold a VERIFIED email equal to the seat's (orders_claims.require_claimant); the census actor is created unverified.
    from django.utils import timezone
    from apps.accounts.models import User
    User.objects.filter(pk=world.actor.pk).update(email_verified_at=timezone.now(),
                                                  email=world.actor.email or f"d09-claimant-{world.actor.pk}@example.test")
    world.actor.refresh_from_db()
    buyer = make_member(world.space, username="d09-ticket-buyer")
    ticket = create_ticket(event, actor=world.actor, name="Census attendee", amount=Decimal("0"))
    with patch("apps.integrations.dispatch.dispatch_email") as deliver:
        response = place(buyer, event, [{"ticket_type_id": ticket.pk, "quantity": 1}],
                         buyer_attends=False, attendees=[world.actor.email])
    assert (response.status_code, response.data.get("code")) == (201, None), response.data
    # 1273 lane 5: the seat address is a private events field; the census reads it inside the same read admission the claim preview
    # (TicketClaimView.get) uses, never bare. The POST view itself reads no encrypted attribute outside its own event_write admission.
    from apps.events.services_write_boundary import read_boundary
    with read_boundary(event, actor=world.actor, command="views_ticketing_claims.TicketClaimView.get",
                       revalidate=lambda fresh: None):
        seat = EventOrderSeat.objects.get(event=event, attendee_email=world.actor.email)
        invite, = [call.kwargs for call in deliver.call_args_list if call.kwargs.get("event") == "ticket_claim_invite"]
        assert (invite["source_id"], invite["to_email"]) == (seat.pk, world.actor.email)
        token = invite_token(seat.pk, invite["source_metadata"]["revision"])
        assert find_claim(token).pk == seat.pk
        require_claimant(seat, world.actor)
    return {"token": token}, {"custom_answers": {}}
