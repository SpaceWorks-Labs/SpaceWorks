"""Local campaign, check-in list, crew and equipment controls."""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d07_sweep_batch06_events import member, new_event


BROADCASTS = "broadcasts-"
DETAIL = BROADCASTS + "detail"
LISTS = "checkin-lists"
LOOKUP = "checkin-list-lookup"
SCAN = "checkin-list-scan"
REORDER = "checkin-list-reorder"
CREW = "crew"
EQUIPMENT = "event-equipment-availability"
CAMPAIGNS = {
    *((DETAIL, method) for method in ("GET", "PATCH", "DELETE")),
    *((BROADCASTS + action, "POST") for action in ("preview", "schedule", "send", "test")),
    (BROADCASTS + "tallies", "GET"),
}
CASES = CAMPAIGNS | {(LISTS, "GET"), (LISTS, "POST"), (LOOKUP, "GET"), (SCAN, "POST"),
                     (REORDER, "POST"), (CREW, "GET"), (CREW, "POST"), (EQUIPMENT, "GET")}


def register_guest(world, event):
    # 1290 sweep: retain an actual confirmed event registration for the audience, list and credentials; backend/apps/events/services_registration.py:38-75,199-241
    from apps.events.services import register

    registration = register(event, member=member(world, "event-guest"), actor=world.actor, staff_registration=True)
    assert registration.status == "registered"
    return registration


def campaign_control(case, event, actor):
    # 1290 sweep: give the actor a private composer draft and a fresh audience proof from its own event; backend/apps/events/programme/broadcast_views.py:25-104 and broadcast_schedule.py:34-66
    from django.utils import timezone
    from apps.accounts.models import User
    from apps.encryption.events_admission import strict_scope
    from apps.events import event_authority
    from apps.events.event_permissions import MANAGE_REGISTRATIONS
    from apps.events.programme.broadcast_preview import create_preview
    from tests.l2_local.helpers import composer

    name, method = case
    campaign = composer(event, actor)
    bindings = {"pk": event.pk, "campaign_id": campaign.pk}
    if method in {"GET", "DELETE"}:
        return bindings, None, None, campaign
    body = {"operation_id": str(uuid4()), "expected_version": campaign.version}
    if method == "PATCH":
        body["draft"] = {"subject": "D07 updated subject", "body": "Welcome {{ name }}", "statuses": ["registered"],
                         "attendance": "any", "design": "classic", "ctas": []}
    if name in {BROADCASTS + "schedule", BROADCASTS + "send", BROADCASTS + "test"}:
        # 1290 sweep: preview within the normal event read admission and verify only the sender's own address; backend/apps/events/programme/broadcast_preview.py:110-124 and broadcast_test.py:25-45
        with strict_scope(fresh=True, request=True):
            event_authority.get_event(actor, event.pk, MANAGE_REGISTRATIONS)
            preview = create_preview(campaign, actor, {"operation_id": uuid4(), "expected_version": campaign.version})
        body["preview_id"] = preview["preview_id"]
        if name == BROADCASTS + "test":
            User.objects.filter(pk=actor.pk, email_verified_at__isnull=True).update(
                email=actor.email or f"d07-broadcast-{actor.pk}@example.test", email_verified_at=timezone.now())
        else:
            body.update(revision=preview["revision"], recipient_count=preview["recipient_count"], confirm=True)
        if name == BROADCASTS + "schedule":
            body["available_at"] = (timezone.now() + timedelta(hours=1)).isoformat()
    return bindings, body, None, campaign


def list_control(case, world, event):
    # 1290 sweep: seed an open list with a confirmed registrant and use the real selector and ordering inputs; backend/apps/events/views_checkin_lists.py:44-102 and checkin_lists.py:60-76,96-111
    from apps.events import checkin_lists

    facts = {"name": "D07 workshop collection", "kind": "workshop", "per_person": 1}
    name, method = case
    if case == (LISTS, "POST"):
        return {}, facts, None, event
    first = checkin_lists.create(event, actor=world.actor, data=facts)
    if name == LISTS:
        return {}, None, None, first
    if name == REORDER:
        second = checkin_lists.create(event, actor=world.actor, data={**facts, "name": "D07 second collection"})
        return {}, {"ordered_ids": [second.pk, first.pk]}, None, (second, first)
    participant = register_guest(world, event)
    target = {"list_id": first.pk}
    if name == LOOKUP:
        return target, None, {"registration_id": participant.pk}, participant
    return target, {"registration_id": participant.pk, "operation_id": str(uuid4())}, None, participant


def control(case, world):
    name, method = case
    event = new_event(world, publish=True)
    if case in CAMPAIGNS:
        register_guest(world, event)
        return campaign_control(case, event, world.actor)
    if name == EQUIPMENT:
        # 1290 sweep: request an eligible local product in the event's actual window; backend/apps/events/views_equipment_window.py:62-75 and equipment_window.py:64-82
        from tests.return_helpers import make_product

        product = make_product(world.space, name="D07 planning stock")
        return {"makerspace_id": world.space.pk, "event_id": event.pk}, None, {"product_ids": str(product.pk)}, product
    if name == CREW:
        # 1290 sweep: roster a live local crew place and target a fresh eligible person on add; backend/apps/events/contributions/views_crew.py:49-67 and crew_workflow.py:122-143
        from apps.events.contributions import crew_workflow

        person = member(world, "event-crew")
        facts = {"crew_role": "Workshop host"}
        if method == "POST":
            return {"pk": event.pk}, {"member_id": person.pk, **facts}, None, person
        return {"pk": event.pk}, None, None, crew_workflow.add(event, actor=world.actor, member=person, **facts)
    bindings, body, query, witness = list_control(case, world, event)
    return {"pk": event.pk, **bindings}, body, query, witness


def assert_control(case, body, data, witness, actions):
    # 1290 sweep: identify the seeded campaign, list or guest and prove the stock-count disclosure split; backend/apps/events/programme/broadcast_views.py:36-104, views_checkin_lists.py:66-102 and equipment_window.py:64-82
    name, method = case
    if name == EQUIPMENT:
        show_counts = "view_inventory" in actions
        assert data["counts_visible"] is show_counts
        row = {"product_id": witness.pk, "name": witness.name, "event_only": False, "status": "available"}
        if show_counts:
            row.update(free=10, committed=0, back_before_window=0, lendable=10)
        assert data["results"] == [row]
    elif name == CREW:
        if method == "GET":
            assert [(row["id"], row["member_id"], row["state"]) for row in data] == [
                (witness.pk, witness.member_id, "approved")]
        else:
            assert (data["member_id"], data["crew_role"], data["state"], data["has_place"]) == (
                witness.pk, body["crew_role"], "approved", True)
    elif name == LISTS:
        if method == "GET":
            assert [(row["id"], row["name"]) for row in data] == [(witness.pk, witness.name)]
        else:
            assert (data["event_id"], data["name"], data["per_person"]) == (witness.pk, body["name"], 1)
    elif name == REORDER:
        assert [(row["id"], row["position"]) for row in data] == [(row.pk, i) for i, row in enumerate(witness, 1)]
    elif name in {LOOKUP, SCAN}:
        assert (data["registration_id"], data["allowed"], data["used"], data["reason"]) == (
            witness.pk, 1, int(name == SCAN), None)
        if name == SCAN:
            assert data["scan_id"] > 0
    elif name == BROADCASTS + "tallies":
        assert data == {"campaign_id": witness.pk, "status": "draft", "total": 0,
                        "delivered": 0, "waiting": 0, "failed": 0, "skipped": 0}
    elif name == BROADCASTS + "preview":
        assert (data["event_id"], data["recipient_count"], data["state"]) == (witness.event_id, 1, "ready")
    elif name == BROADCASTS + "test":
        assert (data["event_id"], data["recipient"]) == (witness.event_id, "self")
    elif method != "DELETE":
        state = "scheduled" if name in {BROADCASTS + "schedule", BROADCASTS + "send"} else "draft"
        assert (data["id"], data["event"], data["status"], data["version"]) == (
            witness.pk, witness.event_id, state, witness.version + int(method != "GET"))
        if method == "PATCH":
            assert data["subject"] == body["draft"]["subject"]
        if state == "scheduled":
            assert data["undo_hold"] is (name == BROADCASTS + "send")
