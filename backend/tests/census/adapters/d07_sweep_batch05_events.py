"""Owned event subjects and live command facts for the D07 role matrix."""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4


BOOKING = {("admin-event-booking-link", "POST"), ("admin-event-booking-replacement", "POST")}
COLLABORATION = {("admin-event-collaboration-inbox", "GET"), ("admin-event-collaboration-respond", "POST"),
                 ("admin-event-collaborators", "GET"), ("admin-event-collaborators", "PUT")}
FEEDBACK = {("admin-event-feedback-responses", "GET"), ("admin-event-feedback-survey", "GET"),
            ("admin-event-feedback-survey-open", "POST"), ("admin-event-feedback-survey-close", "POST")}
OFFLINE = "admin-event-check-in-offline-sync"
QUEUE = "admin-event-broadcast-queue"
STATION = "admin-event-check-in-station-reveal"
CASES = BOOKING | COLLABORATION | FEEDBACK | {
    ("admin-donation-settings", "GET"), ("admin-donations", "GET"), ("admin-eligibility-area", "PUT"),
    ("admin-email-logs", "GET"), ("admin-event-audience-organizations", "PUT"),
    ("admin-event-badges-pdf", "POST"), ("admin-event-check-in-resolve", "POST"),
    ("admin-event-detail", "DELETE"), (OFFLINE, "POST"), (QUEUE, "POST"), (STATION, "POST"),
}
PASSWORD = "D07 station reveal passphrase 45!"


def event(world, *, running=False, ended=False):
    # 1290 sweep: give each case its own draft or its own live attendance/feedback window; backend/apps/events/services_event_details.py:21-59 and services_feedback.py:111-121
    from django.utils import timezone
    from apps.events.services_event_details import create_event
    from tests.events.checkin_helpers import make_event

    now = timezone.now()
    if running or ended:
        start = now - timedelta(hours=2)
        end = now + timedelta(hours=-1 if ended else 1)
        return make_event(world.space, starts_at=start, ends_at=end, status="completed" if ended else "published")
    start = now + timedelta(days=3)
    return create_event(makerspace=world.space, actor=world.actor, title="D07 workshop", description="",
                        starts_at=start, ends_at=start + timedelta(hours=1), location="Workshop", capacity=8,
                        is_public=False)


def participant(event, *, status="registered"):
    from tests.events.checkin_helpers import register
    from tests.rbac_f6_helpers import community_member

    member = community_member(event.makerspace, f"d07-attendee-{uuid4().hex[:10]}").user
    if not member.display_name:  # 1273 lane 5: the registration copies display_name; a certificate refuses a blank recipient_name
        member.display_name = "D07 Attendee"
        member.save(update_fields=["display_name"])
    return register(event, member, status=status)


def booking(world, *, replacement):
    # 1290 sweep: bind the actual event, reservation, epoch and replacement quote; backend/apps/events/views_booking_decision.py:175-189 and views_booking_decision_replacement.py:61-77
    from apps.bookings import services
    from apps.bookings.included_hours import event_venue_exempt
    from apps.bookings.staff_price_confirmation import preview
    from apps.events.booking_decision_service import create_decision
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_sweep_batch04_bookings import new_room
    from tests.rbac_f6_helpers import community_member

    with boundary_tenant_write(world.space.pk):
        target = event(world)
        member = community_member(world.space, f"d07-booking-owner-{uuid4().hex[:10]}").user
        start, end = target.starts_at, target.ends_at
        room = new_room(world)
        original = services.create_booking(room, starts_at=start, ends_at=end, member=member, actor=world.actor)
    generations = world.space.loan_context_generations
    decision = dict(booking_id=original.pk, operation_id=uuid4(), expected_generation=None, expected_revision=0,
                    expected_events_epoch=generations["events"], expected_bookings_epoch=generations["bookings"])
    bound = {"event_id": target.pk}
    if not replacement:
        body = {key: str(value) if key.endswith("epoch") or key == "operation_id" else value
                for key, value in decision.items() if key != "booking_id"}
        return bound, {**body, "existing_booking_id": original.pk, "confirm_billing_owner": "booking"}, original
    create_decision(world.actor, world.space, target.pk, **decision)
    with boundary_tenant_write(world.space.pk):
        services.cancel_booking(original, actor=world.actor)
    exempt = event_venue_exempt(room, member, world.actor, original)
    quote = preview(room, member, start, end, exempt=exempt)
    return bound, {"expected_booking_id": original.pk, "space_id": room.pk, "member_id": member.pk,
                   "starts_at": start.isoformat(), "ends_at": end.isoformat(),
                   "price_confirmation": quote["price_confirmation"]}, original


def collaboration(name, method, world, away):
    # 1290 sweep: invite home from the other space for inbox/respond and invite outward for host routes; backend/apps/events/views_collaborators.py:49-76,87-114,165-204
    from apps.events.collaborator_services import invite_collaborators
    from apps.tenant_migration.gate_runtime import boundary_tenant_write

    if name in {"admin-event-collaboration-inbox", "admin-event-collaboration-respond"}:
        host, partner = away, world.space
    else:
        host, partner = world, away.space
    with boundary_tenant_write(host.space.pk):
        target = event(host)
        if method == "PUT":
            return {"pk": target.pk}, {"slugs": [partner.slug]}, (target.pk, partner.pk)
        row, = invite_collaborators(target, actor=host.actor, slugs=[partner.slug])
    if name == "admin-event-collaboration-respond":
        return {"pk": row.pk}, {"accept": True}, row
    if name == "admin-event-collaboration-inbox":
        return {}, None, row
    return {"pk": target.pk}, None, row


def away_world(base):
    # 1290 sweep: use the existing second tenant's actual host manager for the incoming invitation; backend/apps/events/views_collaborators.py:49-76,165-183
    owner = base.rows[base.away.pk]["makerspaces.MakerspaceMembership"].user
    return SimpleNamespace(space=base.away, actor=owner)


def feedback(name, world):
    # 1290 sweep: use a configured survey, opening it for the close and responses routes; backend/apps/events/services_feedback.py:73-155 and views_feedback_admin.py:59-128
    from apps.events.services_feedback import configure_survey, open_survey, submit_anonymous_feedback
    from apps.tenant_migration.gate_runtime import boundary_tenant_write

    question = {"id": "experience", "label": "How was it?", "type": "short_text", "required": False, "options": []}
    with boundary_tenant_write(world.space.pk):
        target = event(world, ended=True)
        survey = configure_survey(target, actor=world.actor, title="D07 feedback", questions=[question],
                                  anonymous=name == "admin-event-feedback-responses")
        if name in {"admin-event-feedback-survey-close", "admin-event-feedback-responses"}:
            survey = open_survey(target, actor=world.actor)
    if name == "admin-event-feedback-responses":
        response, certificate = submit_anonymous_feedback(target, {"experience": "A useful workshop"})
        assert certificate is None
        return {"pk": target.pk}, None, response
    return {"pk": target.pk}, None, survey


def queue_campaign(target, actor):
    # 1290 sweep: the legacy queue only accepts v1 drafts, which belong to the requesting actor; backend/apps/events/views_broadcasts.py:79-93 and programme/broadcast_draft.py:25-28
    from apps.events.services_broadcasts import compose

    return compose(target, actor, subject="D07 notice", body="A census notice", statuses=["registered"],
                   attendance="any", render_schema_version=1)


def offline_body(target, registration, actor):
    # 1290 sweep: issue the exact event- and actor-bound lease through roster admission; backend/apps/events/services_checkin_roster.py:36-81 and services_checkin_sync.py:23-48
    from django.utils import timezone
    from apps.events.services_checkin_roster import issue_roster

    roster = issue_roster(target, actor=actor, kind="staff")
    return {"lease_token": roster["lease_token"], "operations": [{"operation_id": str(uuid4()),
            "checkin_token": str(registration.checkin_token), "reported_occurred_at": timezone.now().isoformat()}]}


def command(op, world, *, actors, away):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write

    name, method = case = op.bare_name, op.method
    if case in BOOKING:
        return booking(world, replacement=name.endswith("replacement"))
    if case in COLLABORATION:
        return collaboration(name, method, world, away)
    if case in FEEDBACK:
        return feedback(name, world)
    if name == "admin-eligibility-area":
        # 1290 sweep: select a registered area and change its default to a valid audience; backend/apps/groupings/eligibility_schema.py:15-20 and eligibility_views.py:77-82
        return {"area": "booking"}, {"rule": {"audience": "signed_in"}}, None
    if name == QUEUE:
        target = world.objects["event"]
        draft = queue_campaign(target, world.actor)
        world.objects["d07_queue_campaign"] = draft
        return {"pk": target.pk, "campaign_id": draft.pk}, None, draft
    with boundary_tenant_write(world.space.pk):
        if name == "admin-donation-settings":
            # 1290 sweep: persist the structured 80G exemption that populates the legacy response witness; backend/apps/payments/donations/models_donations.py:218-229
            from apps.payments.donations.models import DonationSettings

            row = DonationSettings.for_makerspace(world.space)
            row.is_nonprofit, row.legal_name = True, "D07 Workshop"
            row.tax_exemptions = [{"scheme": "in_80g", "number": "D07-80G",
                                   "valid_from": "2026-01-01", "valid_until": "2027-12-31"}]
            row.save()
            return {}, None, row
        if name == "admin-donations":
            # 1290 sweep: create a gift and its real ledger charge together; backend/apps/payments/donations/services.py:90-127
            from apps.payments.donations.identity import Donor
            from apps.payments.donations.services import create_gift

            actor = world.actor
            gift, _payment = create_gift(world.space, Donor(actor, actor.display_name, actor.email, actor),
                                         amount=Decimal("12.00"))
            return {}, None, gift
        if name == "admin-email-logs":
            # 1290 sweep: the manager sees a retained email log from home; backend/apps/admin_api/views_email_logs.py:62-91
            from apps.integrations.dispatch_outbox import _create_email_log

            log = _create_email_log(makerspace=world.space, to_email=world.actor.email, subject="D07 delivery",
                                    status="sent")
            return {}, None, log
        if name == "admin-event-audience-organizations":
            # 1290 sweep: attach a discoverable organization without giving it event authority; backend/apps/events/views_audience_organizations.py:47-56 and services_audience_organizations.py:36-73
            from apps.organizations.models import Organization

            target = world.objects["event"]
            org = Organization.objects.create(slug=f"d07-audience-{uuid4().hex[:10]}", name="D07 audience",
                                              is_discoverable=True)
            return {"pk": target.pk}, {"organization_ids": [org.pk]}, org
        target = event(world, running=name in {OFFLINE, "admin-event-check-in-resolve", "admin-event-badges-pdf"})
        if name == "admin-event-detail":
            # 1290 sweep: delete an empty unpublished draft; backend/apps/events/views_admin_event_detail.py:188-204
            return {"pk": target.pk}, None, target
        if name == STATION:
            # 1290 sweep: rotate a real station PIN and give each admitted actor a known password; backend/apps/events/views_checkin_station_admin.py:98-107 and backend/apps/makerspaces/station_credentials.py:63-78
            from apps.events.services_station import rotate

            for slug in ("space_manager", "event_manager"):
                actor = type(world.actor).objects.get(pk=actors[slug].pk)
                actor.set_password(PASSWORD)
                actor.save(update_fields=["password"])
            credential, pin = rotate(target, actor=world.actor)
            return {"pk": target.pk}, {"current_password": PASSWORD}, (target, credential.version, pin)
        # 1290 sweep: select a registration of the addressed event, with attendance for badge output; backend/apps/events/views_badges.py:70-89 and views_checkin.py:67-109
        registration = participant(target, status="attended" if name == "admin-event-badges-pdf" else "registered")
    if name == OFFLINE:
        return {"pk": target.pk}, offline_body(target, registration, world.actor), registration
    if name == "admin-event-check-in-resolve":
        return {"pk": target.pk}, {"checkin_token": str(registration.checkin_token)}, registration
    return {"pk": target.pk}, {"registration_ids": [registration.pk], "include_attended": True}, registration


def for_actor(op, prepared, witness, actor):
    # 1290 sweep: an admitted actor uses their own credential or draft on the same event, while refused actors still receive the unmodified home command; backend/apps/events/services_checkin_sync.py:36-47 and programme/broadcast_draft.py:25-28
    from dataclasses import replace

    if op.bare_name == OFFLINE:
        return replace(prepared, body=offline_body(witness.event, witness, actor)), witness
    if op.bare_name == QUEUE:
        draft = queue_campaign(witness.event, actor)
        return replace(prepared, bindings={**prepared.bindings, "campaign_id": draft.pk}), draft
    return prepared, witness


def assert_actor_binding(op, client, prepared, refused_request):
    # 1290 sweep: a privileged peer's lease is still refused and a peer's draft remains indistinguishable from a missing draft; backend/apps/events/services_checkin_sync.py:36-47 and programme/broadcast_draft.py:25-28
    if op.bare_name not in {OFFLINE, QUEUE}:
        return
    from dataclasses import replace
    from tests.census.inventory_census_D07 import MISSING, answer

    reply = refused_request(client, prepared)
    if op.bare_name == OFFLINE:
        assert answer(reply) == (403, "permission_denied")
        return
    missing = refused_request(client, replace(prepared, bindings={**prepared.bindings, "campaign_id": MISSING}))
    assert answer(reply) == answer(missing) == (404, "not_found") and reply.data == missing.data


def assert_control(op, response, witness):
    # 1290 sweep: require the individual seeded rows and successful state change in the declared response; backend/apps/events/views_feedback_admin.py:59-128, views_collaborators.py:87-114,165-204 and services_checkin_sync.py:145-202
    name, method = case = op.bare_name, op.method
    if case not in CASES:
        return
    data = getattr(response, "data", None)
    if name == "admin-donation-settings":
        assert data["tax_exempt_registration_number"] == witness.tax_exempt_registration_number
        assert data["tax_exempt_valid_from"] == witness.tax_exempt_valid_from.isoformat()
        assert data["tax_exempt_valid_until"] == witness.tax_exempt_valid_until.isoformat()
    elif name == "admin-donations":
        assert witness.pk in {row["id"] for row in data}
    elif name == "admin-email-logs":
        assert witness.pk in {row["id"] for row in data["results"]}
    elif name == "admin-eligibility-area":
        area = next(row for row in data["areas"] if row["area"] == "booking")
        assert area["default"] == {"audience": "signed_in"}
    elif name == "admin-event-audience-organizations":
        assert [row["id"] for row in data["audience_organizations"]] == [witness.pk]
    elif name == "admin-event-booking-link":
        assert (data["state"], data["booking_id"], data["billing_owner"]) == ("linked", witness.pk, "booking")
    elif name == "admin-event-booking-replacement":
        assert data["replaces_booking_id"] == witness.pk and data["booking_id"] != witness.pk
    elif name == "admin-event-collaboration-respond":
        assert (data["id"], data["status"]) == (witness.pk, "accepted")
    elif name == "admin-event-collaborators":
        if method == "GET":
            assert [row["id"] for row in data] == [witness.pk]
        else:
            assert [(row["event_id"], row["makerspace_id"], row["status"]) for row in data] == [(*witness, "invited")]
    elif name == "admin-event-collaboration-inbox":
        assert [(row["id"], row["event_id"], row["status"]) for row in data] == [(witness.pk, witness.event_id, "invited")]
    elif name == "admin-event-feedback-survey":
        assert data["survey"]["id"] == witness.pk
    elif name in {"admin-event-feedback-survey-open", "admin-event-feedback-survey-close"}:
        assert (data["id"], data["is_open"]) == (witness.pk, name.endswith("open"))
    elif name == "admin-event-feedback-responses":
        assert [row["id"] for row in data["results"]] == [witness.pk]
    elif name == "admin-event-badges-pdf":
        assert response.content.startswith(b"%PDF-")
    elif name == "admin-event-check-in-resolve":
        assert data["registration_id"] == witness.pk
    elif name == OFFLINE:
        result, = data["results"]
        assert (result["registration_id"], result["outcome"]) == (witness.pk, "applied")
    elif name == QUEUE:
        assert (data["id"], data["status"]) == (witness.pk, "queued")
    elif name == STATION:
        _event, version, pin = witness
        assert (data["version"], data["pin"]) == (version, pin)
