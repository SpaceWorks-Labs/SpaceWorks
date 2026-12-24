from django.utils import timezone
from apps.events.contributions.api_common import envelope
from .help_expiry import live_claim, deadline
from .help_facts import HelpFacts


def help_request(row, *, actor, event, detail=False, member=False, facts=None):
    facts = facts or HelpFacts(actor=actor, event=event)
    own_claim = False
    if member:
        allowed = ["comment", "cancel"] if row.state in ("open", "claimed") else ["reopen"] if row.state == "resolved" else []
    elif facts.queue_manager:
        allowed = ["assign"] if row.state in ("open", "claimed") else ["reopen"] if row.state == "resolved" else []
        if row.state == "claimed":
            allowed.extend(["release", "resolve", "comment"])
    else:
        mentor, _ = facts.mentor
        own_claim = row.claimed_by_id == mentor.pk and live_claim(row)
        allowed = ["release", "resolve", "comment", "renew"] if own_claim else ["claim"] if row.state == "open" else []
    data = {**envelope(row, allowed), "origin": row.origin,
        "team_alias": facts.alias(row),
        "category": row.type.label, "priority": row.priority, "zone": row.structured_zone,
        "timezone_name": event.timezone_name}
    if deadline(row, event) <= timezone.now():
        data["allowed_actions"] = []
    if detail or own_claim:
        data.update(claim_uuid=row.claim_uuid if own_claim else None,
            claim_generation=row.claim_generation, claim_expires_at=row.claim_expires_at,
            expires_at=deadline(row, event), organizer_contact_action=row.type.organizer_contact_action)
    if member or detail:
        data.update(team_id=row.team_id, origin=row.origin, raised_by_role_assignment_id=row.raised_by_role_assignment_id)
    if detail:
        # Caller must enforce current-assignee/manager or own-team access first.
        data["summary"] = row.summary
    if member:
        data["position"] = None
        if row.state == "open":
            data["position"] = facts.position(row)
        data["wait_estimate"] = facts.wait_estimate
    return data


def comment(row):
    return {"id": row.pk, "help_id": row.request_id, "created_at": row.created_at,
            "body": row.body, "origin": row.origin, "request_version": row.request.version}


def booking(row):
    return {**envelope(row, ["cancel"] if row.state == "booked" else []), "slot_id": row.slot_id, "team_id": row.team_id,
            "slot_task": row.slot.task, "slot_starts_at": row.slot.starts_at, "slot_ends_at": row.slot.ends_at,
            "timezone_name": row.event.timezone_name}


def lease(row):
    return {**envelope(row), "state": "active" if row.expires_at > timezone.now() else "expired",
        "lease_uuid": row.lease_uuid, "generation": row.generation,
        "expires_at": row.expires_at, "heartbeat_at": row.heartbeat_at, "team_id": row.team_id, "round_id": row.round_id}


def round_row(row):
    return {**envelope(row), **{key: getattr(row, key) for key in (
        "index", "key", "label", "opens_at", "closes_at", "form_schema", "note_keys", "rating_keys",
        "allow_fresh_eyes_override", "allow_conflict_override", "practice_run_id", "help_trigger_rules")}}
