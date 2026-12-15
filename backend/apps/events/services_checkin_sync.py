from django.utils.translation import gettext
from collections import Counter
from datetime import UTC
from uuid import UUID

from django.core import signing
from django.db import IntegrityError
from django.utils import timezone
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied

from apps.events.checkin_policy import reported_time_is_valid, require_lease_window, sync_is_open
from apps.events.checkin_tokens import read_lease
from apps.events.exceptions import (
    CheckInLeaseExpired,
    DuplicateCheckInOperation,
    EventInvalidTransition,
)
from apps.events.models import Event, EventCheckInEvent, EventRegistration
from apps.events.programme.commands import ProgrammeConflict, fingerprint
from apps.events.services_checkin import mark_attended_with_event
from apps.makerspaces.community_policy import CommunityError
from apps.payments.event_payouts.errors import PayoutError


def validated_lease(
    token,
    event,
    *,
    kind,
    actor=None,
    session_id=None,
    station_version=None,
):
    try:
        lease = read_lease(token)
    except (signing.BadSignature, TypeError, ValueError, KeyError):
        raise AuthenticationFailed(gettext("Invalid check-in lease.")) from None
    expected = (
        lease.get("kind") == kind
        and lease.get("event_id") == event.pk
        and lease.get("makerspace_id") == event.makerspace_id
        and lease.get("actor_id") == (actor.pk if actor is not None else None)
        and lease.get("station_version") == station_version
        and (session_id is None or lease.get("lease_id") == str(session_id))
    )
    if not expected:
        raise PermissionDenied(gettext("Check-in lease authority changed."))
    require_lease_window(event, lease)
    if not sync_is_open(lease):
        raise CheckInLeaseExpired()
    return lease


def synchronize(
    event,
    operations,
    *,
    lease,
    actor,
    source,
    session_id,
    station_version=None,
    badge_receipts=None,
    source_revalidate=None,
):
    from .services_capabilities import admit_capabilities
    from .services_checkin import attendance_admission
    from .services_write_boundary import write_boundary
    def revalidate(fresh):
        from apps.makerspaces.guards import require_module
        from .services_preflight import fresh_actor
        from .services_station import credential_for_event
        if actor is not None:
            from .event_authority import require
            require(fresh_actor(actor), fresh, "check_in")
        else:
            from apps.transaction_guards import in_domain_transaction
            credential = credential_for_event(fresh, lock=in_domain_transaction(), enabled=True)
            if credential is None or credential.version != station_version:
                raise PermissionDenied()
        require_module(fresh.makerspace, "events")
        attendance_admission(fresh, actor=actor, source=source, lease=lease,
            session_id=session_id, station_version=station_version, source_revalidate=source_revalidate)
    event = Event.objects.select_related("makerspace").get(pk=event.pk)
    admit_capabilities(event, "services_checkin_sync.synchronize", actor=actor, revalidate=revalidate)
    used = _used_operations(event, [item["operation_id"] for item in operations])
    intents = {item["operation_id"]: _intent(item) for item in operations}
    actor_id = actor.pk if actor is not None else None
    for operation_id, previous in used.items():
        _check_replay(previous, event, actor_id, source, session_id, intents[operation_id])
    results = [
        _process(
            event,
            item,
            intent=intents[item["operation_id"]],
            used=item["operation_id"] in used,
            lease=lease,
            actor=actor,
            source=source,
            session_id=session_id,
            station_version=station_version,
            source_revalidate=source_revalidate,
        )
        for item in operations
    ]
    from apps.events import services

    counts = Counter(result["outcome"] for result in results)
    payload = {"recorded_at": timezone.now(), "results": results}
    if badge_receipts:
        from .badge_prints import desk_print_on, record_receipts, offline_receipt_admission
        if desk_print_on(event.makerspace):
            # Offline prints are never blocked by the monthly limit; they count when they sync (E-B2).
            def receipt_source(fresh):
                offline_receipt_admission(fresh, actor=actor, lease=lease, source=source,
                    session_id=session_id, station_version=station_version)
                if source_revalidate is not None:
                    source_revalidate(fresh)
            recorded, duplicates = record_receipts(event, badge_receipts, actor=actor, method="offline",
                source_revalidate=receipt_source)
            payload["badge_receipts"] = {"recorded": recorded, "duplicates": duplicates}
    # No-op outcomes still write a summary. Re-admit their signed source under
    # the canonical locks, without opening PII keys merely to append this audit.
    with write_boundary(event, actor=actor, command="services_checkin_sync.synchronize",
                        revalidate=revalidate, prepare_private=False):
        services._audit(event, actor, "event.checkin_sync_processed", event, {
            "lease_id": lease["lease_id"], "station_version": station_version,
            "operation_count": len(results), "outcomes": dict(sorted(counts.items())),
        })
    return payload


def _registration_for(event, raw):
    """The registration a scanned code belongs to: a legacy UUID, or (badge desk print on) a live SWEC2 code."""
    raw = str(raw or "")
    if raw.startswith("SWEC2."):
        from apps.events.badge_prints import desk_print_on
        if not desk_print_on(event.makerspace):
            return None
        from apps.events.credentials.crypto import token_digest
        from apps.events.credentials.models import EventRegistrationCredential
        digest = token_digest(event.pk, raw)
        credential = EventRegistrationCredential.objects.filter(
            token_digest=digest, registration__event=event, registration__credential_mode="v2",
            revoked_at__isnull=True, expires_at__gt=timezone.now(),
        ).select_related("registration").first() if digest else None
        return credential.registration if credential is not None else None
    try:
        token = UUID(raw)
    except (TypeError, ValueError, AttributeError):
        return None
    return EventRegistration.objects.filter(event=event, checkin_token=token, credential_mode="legacy").first()


def _intent(item):
    return fingerprint({"checkin_token": item["checkin_token"],
                        "reported_occurred_at": item["reported_occurred_at"].astimezone(UTC).isoformat()})


def _used_operations(event, operation_ids):
    return EventCheckInEvent.objects.filter(makerspace_id=event.makerspace_id).in_bulk(
        operation_ids, field_name="operation_id",
    )


def _check_replay(previous, event, actor_id, source, session_id, intent):
    # Compare only within the admitted event and caller's source. Station callers
    # have no actor ID, so their signed session establishes ownership instead.
    if previous is None or previous.event_id != event.pk or previous.source != source:
        return
    if previous.actor_id != actor_id or (actor_id is None and previous.session_id != session_id):
        return
    if previous.intent_sha256 and previous.intent_sha256 != intent:
        raise ProgrammeConflict("operation_conflict", gettext("Operation ID was already used for a different check-in."))


def _process(event, item, *, lease, actor, source, session_id, station_version, source_revalidate=None,
             intent="", used=None):
    operation_id = item["operation_id"]
    base = {"operation_id": operation_id}
    if used is None:
        used = EventCheckInEvent.objects.filter(makerspace_id=event.makerspace_id, operation_id=operation_id).exists()
    if used:
        return {**base, "outcome": "duplicate_operation"}
    if event.status not in (Event.Status.PUBLISHED, Event.Status.COMPLETED):
        return {**base, "outcome": "event_unavailable"}
    if not reported_time_is_valid(item["reported_occurred_at"], lease):
        return {**base, "outcome": "outside_window"}
    registration = _registration_for(event, item["checkin_token"])
    if registration is None:
        return {**base, "outcome": "invalid_token"}
    actor_id = actor.pk if actor is not None else None
    if registration.status == EventRegistration.Status.ATTENDED:
        previous = _used_operations(event, [operation_id]).get(operation_id)
        if previous is not None:
            _check_replay(previous, event, actor_id, source, session_id, intent)
            return {**base, "outcome": "duplicate_operation"}
        return {**base, "outcome": "already_attended"}
    if registration.status != EventRegistration.Status.REGISTERED:
        return {**base, "outcome": "registration_changed"}
    try:
        updated, check_in = mark_attended_with_event(
            registration,
            actor=actor,
            source=source,
            operation_id=operation_id,
            attended_at=item["reported_occurred_at"],
            session_id=session_id,
            station_version=station_version,
            lease=lease,
            source_revalidate=source_revalidate,
            intent_sha256=intent,
        )
    except DuplicateCheckInOperation:
        previous = _used_operations(event, [operation_id]).get(operation_id)
        _check_replay(previous, event, actor_id, source, session_id, intent)
        return {**base, "outcome": "duplicate_operation"}
    except PayoutError as exc:
        code = exc.detail.get("code")
        if code not in ("stage_incomplete", "stage_policy_invalid"):
            raise
        return {**base, "outcome": str(code)}
    except CommunityError as exc:
        # EV-27: a minor's guardian consent is missing, expired or withdrawn; report the typed code.
        return {**base, "outcome": exc.error_code}
    except IntegrityError:
        # With the event and registration locked, the remaining expected race is the
        # globally unique operation UUID. Do not query another tenant to prove that
        # collision: the uniform idempotent outcome reveals no cross-tenant row.
        return {**base, "outcome": "duplicate_operation"}
    except EventInvalidTransition:
        fresh_event = Event.objects.only("status").get(pk=event.pk)
        if fresh_event.status not in (Event.Status.PUBLISHED, Event.Status.COMPLETED):
            return {**base, "outcome": "event_unavailable"}
        fresh = EventRegistration.objects.filter(pk=registration.pk).first()
        if fresh and fresh.status == EventRegistration.Status.ATTENDED:
            return {**base, "outcome": "already_attended"}
        return {**base, "outcome": "registration_changed"}
    return {
        **base,
        "outcome": "applied",
        "registration_id": updated.pk,
        "attended_at": check_in.attended_at,
    }
