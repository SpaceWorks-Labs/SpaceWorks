from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from uuid import uuid4
from unittest.mock import Mock

import pytest
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from rest_framework.exceptions import ValidationError

from apps.audit.models import AuditLog
from apps.events.models import Event, EventOrder, EventPassType, EventRegistration, EventVenueFee
from apps.payments.models import Payment, RefundCase
from tests.events.collab_helpers import client_for, make_member
from tests.events.orders_helpers import l6_space, make_staff, place, settle_offline, ticketed_event, verified
from tests.events.test_series_passes import _series
from tests.events.test_venue_fees import _draft, _put
from tests.hackmoney_local.helpers import command, projects, world  # noqa: F401
from tests.peoples_choice_local.test_prize_money_rules import world as choice_world  # noqa: F401

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(("audience", "quantity", "repeat"), [("public", 2, 3), ("member", 1, 2)])
def test_duplicate_ticket_lines_are_refused(audience, quantity, repeat):
    space = l6_space("fx-p-tickets", membership=True)
    _, event, _, ticket = ticketed_event(space, ticket_capacity=5, per_order_limit=2, audience=audience)
    buyer = make_member(space, "fx-p-buyer")
    response = place(buyer, event, [{"ticket_type_id": ticket.pk, "quantity": quantity}] * repeat)
    assert (response.status_code, response.data["code"]) == (400, "order_limit")
    assert not EventOrder.objects.filter(event=event).exists()


def test_pass_replay_and_second_pass_type_share_one_pending_order():
    space = l6_space("fx-p-passes")
    series = _series(space, make_staff(space))
    first = EventPassType.objects.create(makerspace=space, series=series, name="Season", amount=30)
    second = EventPassType.objects.create(makerspace=space, series=series, name="Sponsor", amount=50)
    buyer = verified("fx-p-pass-buyer")
    client = client_for(buyer)
    url = reverse("member-series-passes", kwargs={"makerspace_id": space.pk, "series_id": series.pk})
    key = str(uuid4())
    placed = client.post(url, {"pass_type_id": first.pk}, format="json", HTTP_IDEMPOTENCY_KEY=key)
    replay = client.post(url, {"pass_type_id": first.pk}, format="json", HTTP_IDEMPOTENCY_KEY=key)
    assert placed.status_code == replay.status_code == 201
    assert placed.data["order"]["id"] == replay.data["order"]["id"]
    conflict = client.post(url, {"pass_type_id": second.pk}, format="json", HTTP_IDEMPOTENCY_KEY=key)
    assert (conflict.status_code, conflict.data["code"]) == (409, "idempotency_conflict")
    repeat = client.post(url, {"pass_type_id": second.pk}, format="json")
    assert (repeat.status_code, repeat.data["code"]) == (409, "pass_order_pending")
    assert EventOrder.objects.filter(series=series, buyer=buyer).count() == 1
    assert Payment.objects.filter(makerspace=space, subject_type="event_order").count() == 1
    with pytest.raises(IntegrityError), transaction.atomic():
        EventOrder.objects.create(makerspace=space, series=series, buyer=buyer, kind="pass", currency="inr")


def test_paid_pass_duplicate_seat_is_voided_and_opens_due(django_capture_on_commit_callbacks):
    from apps.events import services
    from apps.events.passes import place_pass_order

    space = l6_space("fx-p-pass-duplicate")
    staff = make_staff(space)
    series = _series(space, staff)
    pass_type = EventPassType.objects.create(makerspace=space, series=series, name="Season", amount=30)
    buyer = verified("fx-p-pass-holder")
    order, payment = place_pass_order(series, member=buyer, actor=buyer, pass_type_id=pass_type.pk)
    event = series.occurrences.order_by("starts_at").first()
    services.register(event, member=buyer, actor=buyer)
    with django_capture_on_commit_callbacks(execute=True):
        settle_offline(payment, staff)
    assert order.seats.get(event=event).status == "void"
    assert not order.seats.filter(status="unclaimed").exists()
    assert order.dues.get(event=event).amount == Decimal("10")
    assert RefundCase.objects.get(payment=payment).status == "open"


def test_order_can_claim_a_seat_after_earlier_free_order_registration_cancelled(django_capture_on_commit_callbacks):
    from apps.events import services

    _, event, staff, ticket = ticketed_event(amount=0)
    buyer = verified("fx-p-reorder")
    basket = [{"ticket_type_id": ticket.pk, "quantity": 1}]
    with django_capture_on_commit_callbacks(execute=True):
        first = place(buyer, event, basket)
    assert first.status_code == 201
    old_seat = EventOrder.objects.get(pk=first.data["order"]["id"]).seats.get()
    with django_capture_on_commit_callbacks(execute=True):
        services.cancel_registration(old_seat.registration, actor=staff)
        retry = place(buyer, event, basket)
    assert retry.status_code == 201
    seat = EventOrder.objects.get(pk=retry.data["order"]["id"]).seats.get()
    assert seat.status == "claimed" and seat.registration_id != old_seat.registration_id


def test_cancelled_order_returns_single_use_promo():
    from apps.events.promos import create_promo

    space, event, staff, ticket = ticketed_event()
    promo, code = create_promo(event, actor=staff, percent_off=10, max_uses=1)
    buyer = verified("fx-p-promo")
    basket = [{"ticket_type_id": ticket.pk, "quantity": 1}]
    order = place(buyer, event, basket, promo_code=code)
    assert order.status_code == 201
    cancel_url = reverse("member-order-cancel", kwargs={"makerspace_id": space.pk, "order_id": order.data["order"]["id"]})
    assert client_for(buyer).post(cancel_url, {}, format="json").status_code == 200
    promo.refresh_from_db()
    assert promo.uses == 0
    assert place(buyer, event, basket, promo_code=code).status_code == 201


def test_pay_window_due_skips_older_cancelled_and_completed_places(django_capture_on_commit_callbacks):
    from apps.events import pay_window
    from apps.events.reminders_payments import sweep_order_checkouts_task
    from apps.payments.services import create_payment
    from tests.parity_0120.e_b5.helpers import world as pay_window_world

    space, event, staff = pay_window_world("fx-p-window", "events.pay_window", capacity=0, amount="15")
    buyer = make_member(space, "fx-p-window-buyer")
    for index in range(51):
        closed = _draft(space)
        Event.objects.filter(pk=closed.pk).update(status="completed" if index % 2 else "cancelled")
        EventRegistration.objects.create(event=closed, member=buyer, status="registered", name="Buyer",
                                         email=buyer.email, pay_by=timezone.now() - timedelta(hours=2))
    active = EventRegistration.objects.create(event=event, member=buyer, status="registered", name="Buyer",
                                              email=buyer.email, pay_by=timezone.now() - timedelta(hours=1))
    assert pay_window.due(50) == [active.pk]
    payment = create_payment(makerspace=space, subject_type="event_registration", subject_id=active.pk,
                             member=buyer, amount=Decimal("15"), currency="inr", created_by=staff)
    with django_capture_on_commit_callbacks(execute=True):
        sweep_order_checkouts_task(limit=50)
    active.refresh_from_db()
    payment.refresh_from_db()
    assert (active.status, active.pay_by, payment.status) == ("cancelled", None, "canceled")


def test_duplicate_event_keeps_ticket_sales_and_visibility_settings(transactional_db):
    space, event, staff, ticket = ticketed_event(
        amount=50, is_hidden=True, seats_per_ticket=4, min_amount=20, pricing_mode="pwyw",
        min_quantity=2, per_order_limit=4, tier_group="tables", tier_rank=3,
    )
    response = client_for(staff).post(f"/api/v1/admin/events/{event.pk}/duplicate/", {}, format="json")
    assert response.status_code == 201
    copy = Event.objects.get(pk=response.data["id"]).ticket_types.get()
    for field in ("amount", "is_hidden", "seats_per_ticket", "pricing_mode", "min_amount",
                  "min_quantity", "per_order_limit", "tier_group", "tier_rank"):
        assert getattr(copy, field) == getattr(ticket, field)


def test_venue_fee_conceals_foreign_payer_and_organization():
    from apps.organizations.models import Organization, OrganizationMakerspace

    space, foreign = l6_space("fx-p-host"), l6_space("fx-p-foreign")
    event, staff = _draft(space), make_staff(space)
    local = make_member(space, "fx-p-local-payer")
    remote = make_member(foreign, "fx-p-foreign-payer")
    organization = Organization.objects.create(name="Foreign cohost", slug="fx-p-foreign-cohost")
    OrganizationMakerspace.objects.create(organization=organization, makerspace=foreign, relationship="affiliate")
    for values in ({"payer_id": remote.pk}, {"payer_id": local.pk, "organization_id": organization.pk}):
        refusal = _put(staff, event, {"mode": "free", **values})
        assert (refusal.status_code, refusal.data["code"]) == (404, "not_found")
        assert "payer_name" not in refusal.data and remote.display_name not in str(refusal.data)
    assert not EventVenueFee.objects.filter(event=event).exists()
    assert _put(staff, event, {"mode": "free", "payer_id": local.pk}).status_code == 200
    EventVenueFee.objects.filter(event=event).update(payer=remote)
    reply = client_for(staff).get(reverse("admin-event-venue-fee", kwargs={"pk": event.pk}))
    assert reply.status_code == 200 and reply.data["payer_name"] == ""
    charge = client_for(staff).post(reverse("admin-event-venue-fee-charge", kwargs={"pk": event.pk}), {}, format="json")
    assert (charge.status_code, charge.data["code"]) == (404, "not_found")
    assert not Payment.objects.filter(makerspace=space, subject_type="event_venue_fee").exists()


def test_a_draft_venue_charge_prevents_deletion():
    from apps.events.venue_fees import charge, configure

    space = l6_space("fx-p-delete")
    event, staff = _draft(space), make_staff(space)
    fee = configure(event, actor=staff, payer=staff, mode="custom", basis="flat", amount=Decimal("10"))
    _, payment = charge(event, actor=staff)
    response = client_for(staff).delete(reverse("admin-event-detail", kwargs={"pk": event.pk}))
    assert (response.status_code, response.data["code"]) == (409, "invalid_transition")
    assert EventVenueFee.objects.filter(pk=fee.pk, event=event).exists()
    assert Payment.objects.filter(pk=payment.pk, status="pending").exists()


def test_voided_deposit_can_be_raised_again_on_reaccepted_place(world):
    from apps.events.judging.deposits import raise_deposit
    from apps.events.programme_charges import close_charge, find_charge
    from tests.hackmoney_local.test_deposits import deposits_on, place as deposit_place

    deposits_on(world)
    row = deposit_place(world)
    original = find_charge(world.event, "event_deposit", row.pk)
    close_charge(event=world.event, subject_type="event_deposit", subject_id=row.pk, actor=world.manager,
                 reason_code="registration_cancelled", audit_action="event.deposit.closed")
    current = raise_deposit(row, world.manager)
    original.refresh_from_db()
    assert current.pk != original.pk and current.status == "pending" and original.status == "canceled"
    assert raise_deposit(row, world.manager).pk == current.pk


@pytest.mark.parametrize("paid", [False, True])
def test_team_readmission_replaces_cancelled_charge_or_voids_the_open_refund(world, paid):
    from apps.events.hackathons.team_payments import close_team_charge, raise_team_charge, team_payment_settled
    from tests.hackmoney_local.test_charge_closures import fees_on

    fees_on(world)
    team = projects(world)[0].team
    original = raise_team_charge(team, world.manager)
    if paid:
        Payment.objects.filter(pk=original.pk).update(status="paid_offline")
    close_team_charge(team, world.manager)
    readmitted = raise_team_charge(team, world.manager)
    if paid:
        assert readmitted.pk == original.pk and team_payment_settled(team)
        assert RefundCase.objects.get(payment=original).status == "void"
    else:
        assert readmitted.pk != original.pk and readmitted.status == "pending"
        assert not team_payment_settled(team)
        assert Payment.objects.get(pk=original.pk).status == "canceled"


def test_undo_team_delete_creates_a_new_charge(world, django_capture_on_commit_callbacks):
    from apps.events.hackathons import team_moderation, team_payments
    from apps.events.hackathons.admission_models import HackathonConfig
    from apps.events.programme_charges import find_charge
    from tests.events.programme.mentoring.helpers import led_team
    from tests.hackmoney_local.helpers import enable
    from tests.hackmoney_local.test_charge_closures import fees_on

    fees_on(world)
    enable(world, "events.team_moderation")
    HackathonConfig.objects.create(event=world.event, enabled=True)
    team = led_team(world.event, verified("fx-p-restore-leader"), "Restored team")
    original = team_payments.raise_team_charge(team, world.manager)
    with django_capture_on_commit_callbacks(execute=True):
        deleted = team_moderation.delete(event_id=world.event.pk, team_id=team.pk, actor=world.manager,
                                         data=command(team.version))
    assert Payment.objects.get(pk=original.pk).status == "canceled"
    restored = team_moderation.restore(event_id=world.event.pk, team_id=team.pk, actor=world.manager,
                                       data=command(deleted.version))
    replacement = find_charge(world.event, "team_registration", team.pk)
    assert replacement.pk != original.pk and replacement.status == "pending"
    assert not team_payments.team_payment_settled(restored)


def test_ineligible_judged_winner_has_no_owed_money_or_payable_award(world):
    from apps.events.judging import prize_reads
    from apps.events.judging.errors import ProgrammeError
    from apps.events.submissions.models_projects import SubmissionSnapshot
    from tests.hackmoney_local.prize_helpers import pay, winning_award

    award, _ = winning_award(world, second_member=False)
    snapshot = SubmissionSnapshot.objects.get(pk=award.submission_snapshot_id)
    type(snapshot.submission).objects.filter(pk=snapshot.submission_id).update(state="withdrawn")
    world.ports.snaps[snapshot.pk] = replace(world.ports.snaps[snapshot.pk], eligible=False)
    with pytest.raises(ProgrammeError) as refused:
        pay(world, award)
    assert (refused.value.status_code, refused.value.detail["code"]) == (409, "project_ineligible")
    assert prize_reads.prize_pool(world.event)["owed"] == 0


def test_withdrawing_paid_winner_opens_one_recovery(world):
    from apps.events.judging.models_prize_money import HackathonPrizeOutcome
    from apps.events.submissions.entry_fees import on_withdrawn
    from apps.events.submissions.models_projects import SubmissionSnapshot
    from tests.hackmoney_local.prize_helpers import pay, winning_award

    award, _ = winning_award(world, second_member=False)
    payout = pay(world, award)
    project = SubmissionSnapshot.objects.get(pk=award.submission_snapshot_id).submission
    for _ in range(2):
        on_withdrawn(event=world.event, project=project, actor=world.manager)
    assert HackathonPrizeOutcome.objects.get(kind="recovery_opened", payout_id=payout["id"]).amount == Decimal("1000")


def test_people_choice_rejects_ineligible_winner(choice_world):
    from apps.events.judging import peoples_choice_money, peoples_choice_payouts
    from apps.events.judging.errors import ProgrammeError
    from apps.events.submissions.models_projects import SubmissionSnapshot

    result, _ = peoples_choice_money.published_prize(choice_world.event)
    standing = result.standings.get(winner=True)
    snapshot = SubmissionSnapshot.objects.get(pk=standing.submission_snapshot_id)
    type(snapshot.submission).objects.filter(pk=snapshot.submission_id).update(state="withdrawn")
    with pytest.raises(ProgrammeError) as refused:
        peoples_choice_payouts.record_payout(choice_world.event.pk, actor=choice_world.manager, data=command(
            0, standing_id=standing.pk, method="upi", reference="UPI-1", paid_on="2026-11-05",
        ))
    assert (refused.value.status_code, refused.value.detail["code"]) == (409, "project_ineligible")
    assert peoples_choice_money.owed(choice_world.event) == 0


def test_staff_can_retry_only_unfinished_deposit_closures(world, monkeypatch, django_capture_on_commit_callbacks):
    from apps.events import programme_charges
    from apps.events.judging import deposits
    from tests.hackmoney_local.test_deposits import deposit, deposits_on, end_event, options_version, place as deposit_place

    deposits_on(world)
    row = deposit_place(world)
    Payment.objects.filter(pk=deposit(row).pk).update(status="paid_offline")
    EventRegistration.objects.filter(pk=row.pk).update(status="attended")
    end_event(world)
    with monkeypatch.context() as failure:
        failure.setattr(programme_charges, "close_charge", Mock(side_effect=RuntimeError("temporary failure")))
        with django_capture_on_commit_callbacks(execute=True):
            deposits.settle(world.event.pk, actor=world.manager, data=command(options_version(world)))
    assert AuditLog.objects.filter(action="event.deposit.close_failed", meta__registration_id=row.pk).exists()
    with django_capture_on_commit_callbacks(execute=True):
        deposits.settle(world.event.pk, actor=world.manager, data=command(options_version(world)))
    assert RefundCase.objects.get(payment=deposit(row)).reason_code == "deposit_returned"


def test_bulk_invites_skip_live_address_and_dispatch_once(monkeypatch):
    from apps.events.services_bulk_invites import bulk_invites

    space = l6_space("fx-p-invites")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"email"})
    space.save(update_fields=["enabled_modules"])
    _, event, staff, _ = ticketed_event(space)
    dispatch = Mock()
    monkeypatch.setattr("apps.events.services_bulk_invites.dispatch_email", dispatch)
    address = "invitee@example.test"
    assert bulk_invites(event, staff, [address]) == 1
    assert bulk_invites(event, staff, [address.upper()]) == 0
    assert event.invites.count() == 1 and dispatch.call_count == 1


def test_modern_mpo_uses_primary_image_in_all_three_validators():
    from apps.events.profile_photos.snapshot import canonical_png
    from apps.events.programme.cover import canonical_cover
    from apps.events.staged_forms.file_validation import inspect_file

    image = Image.new("RGB", (16, 8), "red")
    gain_map = Image.new("RGB", (4, 2), "white")
    output = BytesIO()
    image.save(output, format="MPO", save_all=True, append_images=[gain_map])
    content = output.getvalue()
    assert inspect_file(content, declared_mime="image/jpeg", expected_bytes=len(content))["canonical_mime"] == "image/jpeg"
    assert Image.open(BytesIO(canonical_cover(content))).size == (16, 8)
    assert Image.open(BytesIO(canonical_png(content))).size == (16, 8)


@pytest.mark.parametrize(("mime", "filename"), [("image/heif", "phone.heif"), ("", "phone.heic")])
def test_stage_upload_maps_heif_metadata_to_the_canonical_mime(mime, filename):
    from apps.events.staged_forms.serializers_uploads import StageFileCreateCommand

    upload = StageFileCreateCommand(data=command(1, expected_response_version=1, question_id="photo",
                                                size_bytes=100, filename=filename, mime=mime))
    assert upload.is_valid(), upload.errors
    assert upload.validated_data["mime"] == "image/heic"


@pytest.mark.parametrize(("field", "value"), [("offer_capacity", 3_000_000_000), ("storage_budget_bytes", 2**63)])
def test_hackathon_limits_reject_postgres_overflow(field, value):
    from apps.events.hackathons.serializers_config import ConfigInput

    serializer = ConfigInput(data=command(0, **{field: value}))
    with pytest.raises(ValidationError) as refusal:
        serializer.is_valid(raise_exception=True)
    assert refusal.value.status_code == 400
    assert refusal.value.get_codes() == {field: ["max_value"]}


def test_terminal_venue_fee_failure_stops_automatic_retry(monkeypatch, django_capture_on_commit_callbacks):
    from apps.events import services, venue_fees
    from apps.events.orders_errors import OrderRefused
    from apps.events.venue_fee_retry import retry_unraised_venue_fees

    space = l6_space("fx-p-fee-retry")
    event, staff = _draft(space), make_staff(space)
    fee = venue_fees.configure(event, actor=staff, payer=staff, mode="custom", basis="flat", amount=Decimal("10"))
    clash = Mock(side_effect=OrderRefused("venue_room_already_booked", "Room already booked."))
    monkeypatch.setattr(venue_fees, "refuse_room_already_booked", clash)
    with django_capture_on_commit_callbacks(execute=True):
        services.publish(event, actor=staff)
    fee.refresh_from_db()
    assert (fee.charge_attempts, fee.last_charge_error, fee.charge_retry_blocked) == (1, "venue_room_already_booked", True)
    assert AuditLog.objects.get(action="event.venue_fee_charge_failed", target_id=str(fee.pk)).meta["attempt"] == 1
    EventVenueFee.objects.filter(pk=fee.pk).update(updated_at=timezone.now() - timedelta(hours=1))
    assert retry_unraised_venue_fees()["failed"] == 0
    assert clash.call_count == 1


def test_ticket_transfer_revokes_old_guest_pass_and_issues_one_for_recipient(
    django_capture_on_commit_callbacks,
):
    import secrets
    from apps.events.guest_pass_adapter import ensure_event_pass
    from apps.events.models import EventTicketTransfer
    from apps.events.orders_attendees import token_digest
    from apps.makerspaces.models import GuestPass
    from tests.events.orders_helpers import settings_for
    from tests.events.test_transfers import _offer

    space = l6_space("fx-p-transfer", membership=True)
    space.enabled_features = sorted(set(space.enabled_features) | {"membership.guest_passes", "events.guest_passes"})
    space.save(update_fields=["enabled_features"])
    _, event, _, ticket = ticketed_event(space, amount=0)
    settings_for(event, transfers_allowed=True)
    owner, recipient = verified("fx-p-transfer-owner"), verified("fx-p-transfer-recipient")
    with django_capture_on_commit_callbacks(execute=True):
        assert place(owner, event, [{"ticket_type_id": ticket.pk, "quantity": 1}]).status_code == 201
    registration = event.registrations.get(member=owner)
    old = ensure_event_pass(registration.pk)
    assert old is not None
    assert _offer(owner, registration, recipient.email).status_code == 201
    token = secrets.token_urlsafe(16)
    EventTicketTransfer.objects.filter(registration=registration).update(token_digest=token_digest(token))
    url = reverse("member-ticket-transfer-accept", kwargs={"token": token})
    with django_capture_on_commit_callbacks(execute=True):
        assert client_for(recipient).post(url).status_code == 201
    old.refresh_from_db()
    assert old.status == GuestPass.Status.REVOKED
    assert GuestPass.objects.filter(makerspace=space, holder=recipient, status__in=GuestPass.LIVE_STATUSES).count() == 1


def test_machine_use_totals_take_the_approval_snapshot_and_exclude_voided_booking():
    from apps.events.machine_use_summary import rows_for, totals_for
    from apps.events.models_machine_use import MachineEventCostApproval, MachineEventLink
    from tests.events.test_event_workshop_machines import book, world as machine_world

    space, _, member, event, machine_types, rooms = machine_world("fx-p-machine-use")
    booking = book(rooms[0], member, event)
    link = MachineEventLink.objects.create(
        makerspace=space, event=event, booking=booking, machine_type=machine_types[0], source="manager",
    )
    payment = Payment.objects.get(makerspace=space, subject_type="booking", subject_id=booking.pk)
    MachineEventCostApproval.objects.create(makerspace=space, link=link, decision="approved", amount=2,
                                            currency=payment.currency, payment=payment)
    totals = totals_for(rows_for(event))
    assert Decimal(totals["charged"][payment.currency]) == payment.amount
    assert Decimal(totals["approved_to_event"][payment.currency]) == 2
    type(booking).objects.filter(pk=booking.pk).update(status="cancelled")
    Payment.objects.filter(pk=payment.pk).update(status="canceled")
    totals = totals_for(rows_for(event))
    assert totals["charged"] == totals["approved_to_event"] == {}


def test_ticket_edit_audits_the_old_and_new_terms():
    from apps.events.ticketing_edit import update_ticket

    space, _, staff, ticket = ticketed_event(ticket_capacity=5)
    update_ticket(ticket, actor=staff, amount=Decimal("12.00"), capacity=6, seats_per_ticket=2)
    meta = AuditLog.objects.get(makerspace=space, action="event.ticket_updated", target_id=str(ticket.pk)).meta
    assert meta["before"]["capacity"] == 5 and meta["after"]["capacity"] == 6
    assert meta["before"]["seats_per_ticket"] == 1 and meta["after"]["seats_per_ticket"] == 2
    assert Decimal(meta["before"]["amount"]) == 10 and Decimal(meta["after"]["amount"]) == 12


def test_failed_team_close_is_listed_and_staff_can_close_it(world, monkeypatch, django_capture_on_commit_callbacks):
    from apps.events.hackathons import team_payments
    from tests.hackmoney_local.test_charge_closures import fees_on

    fees_on(world)
    team = projects(world)[0].team
    payment = team_payments.raise_team_charge(team, world.manager)
    with monkeypatch.context() as failing:
        failing.setattr(team_payments, "close_team_charge", Mock(side_effect=RuntimeError("temporary failure")))
        with django_capture_on_commit_callbacks(execute=True):
            team.state = "disbanded"
            team.save()
    assert AuditLog.objects.filter(action="event.team.payment_close_failed", target_id=str(team.pk)).exists()
    listing = reverse("events-programme-admin-team-charges-missing", kwargs={"pk": world.event.pk})
    closing = reverse("events-programme-admin-team-charges-raise", kwargs={"pk": world.event.pk, "team_id": team.pk})
    client = client_for(world.manager)
    response = client.get(listing)
    assert (response.status_code, response.data.get("code")) == (200, None)
    assert [(row["team_id"], row["required_action"]) for row in response.data["results"]] == [(team.pk, "close")]
    body = command(0, action="close")
    with django_capture_on_commit_callbacks(execute=True):
        closed = client.post(closing, body, format="json", HTTP_IDEMPOTENCY_KEY=str(body["operation_id"]))
        assert (closed.status_code, closed.data.get("code")) == (200, None)
    assert Payment.objects.get(pk=payment.pk).status == "canceled"
    assert client.get(listing).data["results"] == []


def test_prize_pool_omits_money_from_another_currency():
    from apps.events.judging.options import currency
    from apps.events.judging.prize_reads import prize_pool
    from apps.payments.models import Sponsor, SponsorshipCharge
    from apps.payments.services import create_payment

    space = l6_space("fx-p-prize-currencies")
    staff, event = make_staff(space), _draft(space)
    money = currency(space)
    other = "usd" if money != "usd" else "eur"
    sponsor = Sponsor.objects.create(makerspace=space, name="Event sponsor", created_by=staff)
    for code, amount in ((money, Decimal("20")), (other, Decimal("10"))):
        charge = SponsorshipCharge.objects.create(makerspace=space, sponsor=sponsor, event=event, earmark="prize_pool",
                                                  amount=amount, currency=code, created_by=staff)
        payment = create_payment(makerspace=space, subject_type="sponsorship", subject_id=charge.pk,
                                 member=None, amount=amount, currency=code, created_by=staff)
        Payment.objects.filter(pk=payment.pk).update(status="paid_offline")
    assert prize_pool(event)["currency"] == money
    assert prize_pool(event)["sponsor_funded"] == Decimal("20")


def test_clone_preserves_sponsor_direct_item_prize(transactional_db):
    from apps.events.contributions.models_roles import EventSponsor
    from apps.events.judging.models_definitions import HackathonPrize
    from apps.events.hackathons.admission_models import HackathonCocRevision, HackathonConfig
    from apps.events.services_clone import duplicate_event
    from tests.events.staff_grant_helpers import grant_fixture

    space, manager, _, event, _ = grant_fixture()
    HackathonConfig.objects.create(event=event, enabled=True, team_max=5)
    HackathonCocRevision.objects.create(event=event, revision=1, body="Respect other makers.")
    sponsor = EventSponsor.objects.create(event=event, makerspace=space, label="Hardware sponsor")
    HackathonPrize.objects.create(event=event, sponsor=sponsor, name="Tools", kind="item", funding="sponsor_direct",
                                  estimated_value=Decimal("200"), value_text="Tool set")
    clone = duplicate_event(event, actor=manager)
    prize = HackathonPrize.objects.get(event=clone)
    assert (prize.kind, prize.funding, prize.estimated_value, prize.value_text) == (
        "item", "sponsor_direct", Decimal("200"), "Tool set",
    )


def test_split_audit_preserves_previous_amounts_and_underallocation_remains_owed(world):
    from apps.events.judging import prize_shares
    from apps.events.judging.payout_split import award_status, owed_amount
    from tests.hackmoney_local.prize_helpers import pay, winning_award

    award, members = winning_award(world)
    for amounts in (["400.00", "300.00"], ["300.00", "300.00"]):
        split = [{"member_id": member, "amount": amount} for member, amount in zip(members, amounts)]
        prize_shares.record_split(world.event.pk, award.pk, actor=world.manager, data=command(0, shares=split))
    audit = AuditLog.objects.filter(action="event.prize.split_recorded", target_id=str(award.pk)).latest("pk").meta
    assert [Decimal(share["amount"]) for share in audit["before"]] == [400, 300]
    assert [Decimal(share["amount"]) for share in audit["after"]] == [300, 300]
    for member in members:
        pay(world, award, recipient=member)
    assert award_status(award) == "part_paid" and owed_amount(award) == Decimal("400")


def test_declined_share_is_reproposed_after_partial_payout(world):
    from apps.events.judging import prize_shares
    from tests.hackmoney_local.prize_helpers import pay, user, winning_award

    award, (leader, teammate) = winning_award(world)
    proposed = prize_shares.propose(world.event.pk, award.pk, actor=user(leader), data=command(0, shares=[
        {"member_id": leader, "amount": "600"}, {"member_id": teammate, "amount": "400"},
    ]))
    previous = next(share for share in proposed["shares"] if share["member_id"] == teammate)
    prize_shares.respond(world.event.pk, previous["id"], actor=user(teammate), data=command(previous["version"]),
                         accept=False)
    pay(world, award, recipient=leader)
    reproposed = prize_shares.propose(world.event.pk, award.pk, actor=user(leader), data=command(0, shares=[
        {"member_id": teammate, "amount": "400"},
    ]))
    by_member = {share["member_id"]: share for share in reproposed["shares"]}
    assert by_member[leader]["state"] == "confirmed"
    assert by_member[teammate]["state"] == "proposed" and by_member[teammate]["id"] != previous["id"]


def test_membership_expiry_scans_use_distinct_cursor_labels(monkeypatch):
    from types import SimpleNamespace
    from apps.makerspaces import membership_admission_payments

    pages = Mock(return_value=[])
    monkeypatch.setattr(membership_admission_payments.bounded, "page", pages)
    space = l6_space("fx-p-admission")
    membership_admission_payments.cancel_for_admitted_member(
        None, SimpleNamespace(makerspace=space, user=verified("fx-p-admitted")),
    )
    membership_admission_payments.sweep_admissions()
    assert sorted(call.args[1] for call in pages.call_args_list) == [
        "membership-admissions:expiry",
        "membership-admissions:form-reminder",
        "membership-admissions:settlement",
        "membership-admissions:stranded",
        "membership-admissions:unhold",
        "membership-charges:left",
        "membership-payments:claim",
        "membership-payments:confirmation",
    ]


def test_member_can_reapply_for_a_withdrawn_shift_signup():
    from tests.events.route_helpers_cx11a_a3 import personal, send, staff_world

    space, _, _, rows = staff_world(False)
    event, posting, role, shift, signup = (rows[name] for name in ("event", "posting", "volunteer", "shift", "signup"))
    posting.state = "open"
    posting.save(update_fields=["state"])
    role.state, role.consent_revision = "approved", rows["config"].coc_revision
    role.save(update_fields=["state", "consent_revision"])
    signup.state = "withdrawn"
    signup.save(update_fields=["state"])
    client = personal(rows, False)
    result = send(client, "member-shift-apply", {"makerspace_id": space.pk, "pk": event.pk, "shift_id": shift.pk},
                  command(shift.version, role_assignment_id=role.pk))
    assert (result.status_code, result.data.get("code")) == (201, None)
    assert result.data["id"] == signup.pk and result.data["state"] == "applied"


def test_volunteer_import_filters_before_limiting_and_reconciles_pending_minutes(monkeypatch):
    from apps.events import volunteer_hours_adapter as adapter
    from apps.events.contributions.models_roles import EventRoleAssignment, EventRolePosting
    from apps.events.contributions.models_shifts import EventContributionHours, EventShift, EventShiftSignup
    from apps.makerspaces.models import VolunteerHourEntry

    monkeypatch.setattr(adapter, "volunteer_on", lambda _: True)
    monkeypatch.setattr(adapter, "feature_enabled", lambda *_: True)
    space = l6_space("fx-p-hours", membership=True)
    staff, event = make_staff(space), _draft(space)
    guest, member = verified("fx-p-hours-guest"), make_member(space, "fx-p-hours-member")
    posting = EventRolePosting.objects.create(
        event=event, makerspace=space, role="volunteer", title="Event crew",
        opens_at=event.starts_at - timedelta(days=1), closes_at=event.starts_at,
    )
    assignments = {user.pk: EventRoleAssignment.objects.create(
        event=event, makerspace=space, member=user, posting=posting, role="volunteer",
    ) for user in (guest, member)}
    shifts = EventShift.objects.bulk_create([
        EventShift(event=event, makerspace=space, posting=posting, task="Door",
                   starts_at=event.starts_at, ends_at=event.ends_at, signup_deadline=event.starts_at)
        for _ in range(502)
    ])
    signups = EventShiftSignup.objects.bulk_create([
        EventShiftSignup(event=event, makerspace=space, shift=shift, assignment=assignments[user.pk], member=user)
        for shift, user in zip(shifts, [guest] * 501 + [member])
    ])
    hours = EventContributionHours.objects.bulk_create([
        EventContributionHours(event=event, makerspace=space, signup=signup, state="verified", minutes=60)
        for signup in signups
    ])[-1]
    assert adapter.import_verified_hours(staff, space) == 1
    entry = VolunteerHourEntry.objects.get(makerspace=space, source_ref=hours.pk)
    assert (entry.member_id, entry.minutes) == (member.pk, 60)
    EventContributionHours.objects.filter(pk=hours.pk).update(state="adjusted", minutes=20)
    assert adapter.import_verified_hours(staff, space) == 0
    entry.refresh_from_db()
    assert entry.minutes == 20
    assert AuditLog.objects.get(action="membership.volunteer_hours_corrected", target_id=str(entry.pk)).meta == {
        "previous_minutes": 60, "corrected_minutes": 20,
    }


def test_stage_pdf_download_supplies_an_extension(monkeypatch):
    from types import SimpleNamespace
    from django.test import RequestFactory
    from apps.events.staged_forms import upload_reads

    asset = SimpleNamespace(pk=14, actual_bytes=25, expires_at=None, object_key="staged/file", final_version_id="",
                            canonical_mime="application/pdf")
    monkeypatch.setattr(upload_reads, "authorize", lambda *args, **kwargs: (asset, ""))
    monkeypatch.setattr("apps.events.staged_forms.storage.storage",
                        lambda: SimpleNamespace(bucket="test-bucket", read_range=Mock()))
    response = upload_reads.download(RequestFactory().head("/download/"))
    assert response.status_code == 200
    assert response["Content-Disposition"] == 'attachment; filename="stage-file-14.pdf"'
