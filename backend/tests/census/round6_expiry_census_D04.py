"""Family proofs, round 6 (decision 627 completion): expiries, grace periods, cutoffs, deadlines.

Every witness freezes the instant at the exact boundary -/+ one microsecond using the shared
probe driver, in the scenario's New York day (spring/fall DST, month, leap and year ends). The
expected outcomes are literals from the documented contract of each family, never read back
from the function under test:

* liveness   - a credential/grant/token is usable strictly BEFORE its expiry (``expires_at > now``)
* window     - an opening instant is inclusive, a closing instant is exclusive unless stated
* cutoff     - a registration/cancellation/transfer cutoff is exclusive at the cutoff instant
* grace      - a fixed duration added to the deadline (absolute seconds, not wall-clock)
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.adapters.d04_boundaries import edge_probes
from tests.census.adapters.d04_points import Probe, point_adapter
from tests.census.scenarios_census_D04 import EDGE, key

BEFORE_ONLY = (True, False, False)   # live before the boundary, dead at and after it
FROM_BOUNDARY = (False, True, True)  # dead before the boundary, live at and after it


def outcomes(pattern):
    return tuple(Probe(expected=value) for value in pattern)


def challenge(case, patch):
    end = case.bounds[1]
    fresh = NS(consumed_at=None, failed_attempts=0, expires_at=end)
    yield from edge_probes(end, outcomes(BEFORE_ONLY), lambda at: {"self": fresh, "now": at})
    for attempts, usable in ((4, True), (5, False)):
        row = NS(consumed_at=None, failed_attempts=attempts, expires_at=end)
        yield Probe({"self": row, "now": end - EDGE}, usable)
    yield Probe({"self": NS(consumed_at=end - EDGE, failed_attempts=0, expires_at=end), "now": end - EDGE}, False)


def pii_window(case, patch):
    start, end = case.bounds
    grant = NS(closed_at=None, opened_at=start, expires_at=end)
    yield from edge_probes(start, outcomes(FROM_BOUNDARY), lambda at: {"self": grant, "now": at})
    yield from edge_probes(end, outcomes(BEFORE_ONLY), lambda at: {"self": grant, "now": at})
    closed = NS(closed_at=start, opened_at=start, expires_at=end)
    yield Probe({"self": closed, "now": start + EDGE}, False)


def enrollment_open(case, patch):
    end = case.bounds[1]
    row = NS(used_at=None, revoked_at=None, expires_at=end)
    yield from edge_probes(end, outcomes(BEFORE_ONLY), lambda at: {"self": row, "now": at})
    yield Probe({"self": NS(used_at=end - EDGE, revoked_at=None, expires_at=end), "now": end - EDGE}, False)
    yield Probe({"self": NS(used_at=None, revoked_at=end - EDGE, expires_at=end), "now": end - EDGE}, False)


def optional_expiry(case, patch):
    """Grants whose ``expires_at`` may be NULL (never expires) and which can be revoked."""
    end = case.bounds[1]
    row = NS(revoked_at=None, expires_at=end)
    yield from edge_probes(end, outcomes(BEFORE_ONLY), lambda at: {"self": row, "now": at})
    yield Probe({"self": NS(revoked_at=None, expires_at=None), "now": end + timedelta(days=3650)}, True)
    yield Probe({"self": NS(revoked_at=end - EDGE, expires_at=None), "now": end - EDGE}, False)


def invite_link(case, patch):
    end = case.bounds[1]
    link = NS(revoked_at=None, uses=0, max_uses=1, expires_at=end)
    yield from edge_probes(end, outcomes(BEFORE_ONLY), lambda at: {"self": link, "now": at})
    yield Probe({"self": NS(revoked_at=None, uses=1, max_uses=1, expires_at=None), "now": end}, False)
    yield Probe({"self": NS(revoked_at=None, uses=0, max_uses=1, expires_at=None), "now": end}, True)


def recovery_envelope(case, patch):
    from apps.accounts.models import PasswordResetEnvelopeStatus

    end = case.bounds[1]
    row = NS(purpose="reset", digest_is_live=True, status=PasswordResetEnvelopeStatus.ISSUED,
             consumed_at=None, expires_at=end, attempts=0)
    yield from edge_probes(end, outcomes(BEFORE_ONLY), lambda at: {"row": row, "purpose": "reset", "now": at})
    for attempts, usable in ((4, True), (5, False)):
        row.attempts = attempts
        yield Probe({"row": row, "purpose": "reset", "now": end - EDGE}, usable)


def whatsapp_session(case, patch):
    inbound = case.bounds[1]
    endpoint = NS(last_inbound_at=inbound)
    # Window is (inbound, inbound + 24h): the 24 hours are absolute, never wall-clock.
    yield from edge_probes(inbound + timedelta(hours=24), outcomes(BEFORE_ONLY),
                           lambda at: {"endpoint": endpoint, "now": at})
    yield from edge_probes(inbound, outcomes(FROM_BOUNDARY), lambda at: {"endpoint": endpoint, "now": at})
    yield Probe({"endpoint": NS(last_inbound_at=None), "now": inbound}, False)


def transfer_window(case, patch):
    from apps.events import transfer_window as transfers
    from apps.events.models import Event, EventRegistration

    start = case.bounds[1]
    event = NS(starts_at=start, status="published", Status=Event.Status, registration_requires_approval=False)
    registration = NS(event=event, status=EventRegistration.Status.REGISTERED)
    for hours in (2, 0, None):
        settings_row = NS(transfers_allowed=True, transfer_cutoff_hours=hours)
        cutoff = start - timedelta(hours=hours or 0)

        def bind(at):
            patch.setattr(transfers.timezone, "now", lambda: at)
            return {"registration": registration, "settings_row": settings_row}

        yield from edge_probes(cutoff, outcomes(BEFORE_ONLY), bind)
    settings_row = NS(transfers_allowed=False, transfer_cutoff_hours=0)
    patch.setattr(transfers.timezone, "now", lambda: start - timedelta(days=1))
    yield Probe({"registration": registration, "settings_row": settings_row}, False)


def registration_cutoff(case, patch):
    start = case.bounds[1]
    base = {"starts_at": start}
    yield Probe({"event": NS(registration_cutoff_at=start - timedelta(days=1), registration_cutoff_lead_minutes=30, **base)},
                start - timedelta(days=1))  # an explicit cutoff wins over the lead time
    yield Probe({"event": NS(registration_cutoff_at=None, registration_cutoff_lead_minutes=90, **base)},
                start - timedelta(minutes=90))
    yield Probe({"event": NS(registration_cutoff_at=None, registration_cutoff_lead_minutes=0, **base)}, start)
    yield Probe({"event": NS(registration_cutoff_at=None, registration_cutoff_lead_minutes=None, **base)}, None)


def registration_open(case, patch):
    from apps.events.models import Event

    start, end = case.bounds
    event = NS(status="published", Status=Event.Status, starts_at=end, ends_at=end + timedelta(hours=3),
               registration_cutoff_at=start, registration_cutoff_lead_minutes=None)
    yield from edge_probes(start, outcomes(BEFORE_ONLY), lambda at: {"event": event, "now": at})
    event.registration_cutoff_at = None
    yield from edge_probes(event.ends_at, outcomes(BEFORE_ONLY), lambda at: {"event": event, "now": at})
    event.registration_cutoff_lead_minutes = 30
    yield from edge_probes(end - timedelta(minutes=30), outcomes(BEFORE_ONLY), lambda at: {"event": event, "now": at})
    event.status = "draft"
    yield Probe({"event": event, "now": start - timedelta(days=1)}, False)


def ticket_sales(case, patch):
    end = case.bounds[1]
    ticket = NS(sales_end_at=end, capacity=0)
    yield from edge_probes(end, outcomes(FROM_BOUNDARY),
                           lambda at: {"event": NS(), "ticket": ticket, "now": at})
    yield Probe({"event": NS(), "ticket": NS(sales_end_at=None, capacity=0), "now": end}, False)


def fresh_signup(case, patch):
    created = case.bounds[1]
    row = NS(created_at=created)
    long_lead = -86400
    # Fresh = signed up strictly within the last 12 hours, only for a lead of >= 24 hours.
    yield from edge_probes(created + timedelta(hours=12), outcomes(BEFORE_ONLY),
                           lambda at: {"row": row, "offset_seconds": long_lead, "now": at})
    for offset, expected in ((-86399, False), (-86400, True), (-604800, True), (-3600, False)):
        yield Probe({"row": row, "offset_seconds": offset, "now": created + timedelta(hours=1)}, expected)


def stage_cutoff(case, patch):
    end = case.bounds[1]
    event = NS(ends_at=end + timedelta(hours=5))
    for grace in (0, 15, 1440):
        yield Probe({"stage": NS(deadline=end, grace_minutes=grace), "event": event}, end + timedelta(minutes=grace))
    yield Probe({"stage": NS(deadline=None, grace_minutes=15), "event": event}, event.ends_at + timedelta(minutes=15))


def departure(case, patch):
    start, end = case.bounds
    booking = NS(departed_at=None, status="confirmed", starts_at=start, ends_at=end)
    early = start - timedelta(minutes=30)
    yield from edge_probes(early, outcomes(FROM_BOUNDARY),
                           lambda at: {"booking": booking, "now": at, "source": "staff"})
    late = end + timedelta(hours=48)
    yield from edge_probes(late, (Probe(expected=True), Probe(expected=True), Probe(expected=False)),
                           lambda at: {"booking": booking, "now": at, "source": "member"})  # inclusive close
    yield Probe({"booking": booking, "now": late + EDGE, "source": "staff"}, True)
    yield Probe({"booking": NS(departed_at=end, status="confirmed", starts_at=start, ends_at=end),
                 "now": start, "source": "staff"}, False)
    yield Probe({"booking": NS(departed_at=None, status="cancelled", starts_at=start, ends_at=end),
                 "now": start, "source": "staff"}, False)


def arrival(case, patch):
    start, end = case.bounds
    booking = NS(status="confirmed", space=NS(is_active=True), starts_at=start, ends_at=end)
    yield from edge_probes(start - timedelta(minutes=30), outcomes(FROM_BOUNDARY), lambda at: {"booking": booking, "now": at})
    yield from edge_probes(end, (Probe(expected=True), Probe(expected=True), Probe(expected=False)),
                           lambda at: {"booking": booking, "now": at})


def venue_cover(case, patch):
    start, end = case.bounds
    event = NS(starts_at=start, ends_at=end)
    covers, not_covered = "covers", "not_covered"
    yield from edge_probes(start, (Probe(expected=covers), Probe(expected=covers), Probe(expected=not_covered)),
                           lambda at: {"event": event, "booking": NS(starts_at=at, ends_at=end + timedelta(hours=1))})
    yield from edge_probes(end, (Probe(expected=not_covered), Probe(expected=covers), Probe(expected=covers)),
                           lambda at: {"event": event, "booking": NS(starts_at=start - timedelta(hours=1), ends_at=at)})


def card_standing(case, patch):
    """Cards expire INCLUSIVELY at their expiry instant (``expires_at <= now``)."""
    from apps.id_programmes import holders

    end = case.bounds[1]

    def bind(at):
        patch.setattr(holders.timezone, "now", lambda: at)
        return {"card": NS(status="approved", expires_at=end)}

    yield from edge_probes(end, (Probe(expected="valid"), Probe(expected="expired"), Probe(expected="expired")), bind)
    yield Probe({"card": NS(status="revoked", expires_at=end)}, "revoked")
    yield Probe({"card": NS(status="pending", expires_at=end)}, None)
    yield Probe({"card": NS(status="approved", expires_at=None)}, "valid")


def event_card_standing(case, patch):
    from apps.events import id_cards_holder

    end = case.bounds[1]

    def bind(at):
        patch.setattr(id_cards_holder.timezone, "now", lambda: at)
        return {"card": NS(status="issued", valid_until=end, event=NS(status="published"))}

    yield from edge_probes(end, (Probe(expected="valid"), Probe(expected="expired"), Probe(expected="expired")), bind)
    yield Probe({"card": NS(status="revoked", valid_until=end)}, "revoked")
    yield Probe({"card": NS(status="issued", valid_until=end, event=NS(status="cancelled"))}, "revoked")


def stale_claim(case, patch):
    from apps.integrations import smtp_validation

    patch.setattr(smtp_validation, "email_task_hard_limit", lambda: 100)
    patch.setattr(smtp_validation, "SENDING_CLAIM_STALE_BUFFER_SECONDS", 20)
    claimed = case.bounds[1]

    def bind(at):
        patch.setattr(smtp_validation.timezone, "now", lambda: at)
        return {"log": NS(updated_at=claimed)}

    # Stale once the claim is at least 120 seconds old, inclusive.
    stale_at = claimed + timedelta(seconds=120)
    yield from edge_probes(stale_at, (Probe(expected=False), Probe(expected=True), Probe(expected=True)), bind)


def retry_backoff(case, patch):
    now = case.now
    for attempts, seconds in ((0, 1), (1, 2), (2, 4), (11, 2048), (12, 3600), (13, 3600), (40, 3600)):
        yield Probe({"now": now, "attempts": attempts}, now + timedelta(seconds=seconds))


def restore_window(case, patch):
    cancelled = case.bounds[1]
    yield Probe({"instance": NS(cancelled_at=cancelled)}, cancelled + timedelta(minutes=5))
    yield Probe({"instance": NS(cancelled_at=None)}, None)


CASES = {key(module, name): point_adapter(key(module, name), witnesses) for module, name, witnesses in (
    ("accounts.models_email", "EmailVerificationChallenge.is_usable", challenge),
    ("accounts.models_phone", "PhoneVerificationChallenge.is_usable", challenge),
    ("accounts.models_pii_access", "PlatformPiiAccessGrant.is_active", pii_window),
    ("devices.models_identity", "DeviceEnrollment.is_open", enrollment_open),
    ("machines.models_access_grants", "MachineAccessGrant.is_live", optional_expiry),
    ("machines.models_certifications", "CertificationGrant.is_active", optional_expiry),
    ("machines.models_induction", "GuestCertificationGrant.is_active", optional_expiry),
    ("makerspaces.models_membership_invites", "MembershipInviteLink.live", invite_link),
    ("accounts.recovery_locks", "usable", recovery_envelope),
    ("integrations.notification_wa_window", "in_session_window", whatsapp_session),
    ("events.transfer_window", "transfer_window_open", transfer_window),
    ("events.capacity", "effective_registration_cutoff", registration_cutoff),
    ("events.capacity", "registration_is_open", registration_open),
    ("events.ticket_tiers", "_finished", ticket_sales),
    ("events.reminders", "fresh_signup", fresh_signup),
    ("events.submissions.stage_runtime", "base_cutoff", stage_cutoff),
    ("bookings.services_departure", "can_depart", departure),
    ("bookings.services_arrival_policy", "arrival_eligible", arrival),
    ("events.venue_state", "coverage", venue_cover),
    ("id_programmes.holders", "standing", card_standing),
    ("events.id_cards_holder", "standing", event_card_standing),
    ("integrations.smtp_validation", "sending_claim_is_stale", stale_claim),
    ("devices.services_commands", "retry_at", retry_backoff),
    ("operations.cancellation_restore", "restore_deadline", restore_window),
)}
