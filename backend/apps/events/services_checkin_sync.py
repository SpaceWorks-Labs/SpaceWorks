from collections import Counter
from datetime import UTC
from hashlib import sha256
from uuid import UUID

from django.core import signing
from django.db import IntegrityError, connection, transaction
from django.db.backends.utils import names_digest
from django.utils import timezone
from django.utils.translation import gettext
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
from apps.hardware_requests.lending_privacy import LENDING_RULES, LendingRulesNotMet
from apps.makerspaces.community_policy import CommunityError
from apps.payments.event_payouts.errors import PayoutError


# Two-int advisory locks are separate from bigint locks. A negative namespace
# also keeps these keys outside the existing positive namespaces and tenant IDs.
OPERATION_LOCK_NAMESPACE = -734_412
CHECKIN_TABLE = EventCheckInEvent._meta.db_table
OPERATION_UNIQUE_NAMES = {
    f"{CHECKIN_TABLE}_operation_id_key",
    f"{CHECKIN_TABLE}_operation_id_{names_digest(CHECKIN_TABLE, 'operation_id', length=8)}_uniq",
}


class _PreparationRequired(Exception):
    """The locked preflight found attendance or badge receipts to write."""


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
    from apps.events import services

    from .badge_prints import desk_print_on, offline_receipt_admission, record_receipts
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

    command = "services_checkin_sync.synchronize"
    event = admit_capabilities(event, command, actor=actor, revalidate=revalidate)
    intents = {item["operation_id"]: _intent(item) for item in operations}
    actor_id = actor.pk if actor is not None else None

    def receipt_source(fresh):
        offline_receipt_admission(fresh, actor=actor, lease=lease, source=source,
                                  session_id=session_id, station_version=station_version)
        if source_revalidate is not None:
            source_revalidate(fresh)

    # Check replays under the event lock before contacting the key broker, and
    # repeat after preparation in case another batch committed in between.
    prepare_private = False
    while True:
        try:
            with write_boundary(event, lock_only_tenants=(),
                pii_tenants=(event.makerspace_id,), write_tenants=(event.makerspace_id,),
                actor=actor, command=command, revalidate=revalidate,
                prepare_private=prepare_private):
                fresh = Event.objects.select_related("makerspace").get(pk=event.pk)
                used = _used_operations(fresh, intents)
                for operation_id, previous in used.items():
                    _check_replay(previous, fresh, actor_id, source, session_id, intents[operation_id])
                if prepare_private:
                    _lock_operations(intents)
                results = [
                    _process(
                        fresh, item, intent=intents[item["operation_id"]],
                        used=item["operation_id"] in used, lease=lease, actor=actor,
                        source=source, session_id=session_id, station_version=station_version,
                        source_revalidate=source_revalidate, prepared=prepare_private,
                    )
                    for item in operations
                ]
                payload = {"recorded_at": timezone.now(), "results": results}
                if badge_receipts and desk_print_on(fresh.makerspace):
                    if not prepare_private:
                        raise _PreparationRequired()
                    # Offline prints count when synced, even above the monthly limit (E-B2).
                    recorded, duplicates = record_receipts(fresh, badge_receipts, actor=actor,
                        method="offline", source_revalidate=receipt_source)
                    payload["badge_receipts"] = {"recorded": recorded, "duplicates": duplicates}
                counts = Counter(result["outcome"] for result in results)
                services._audit(fresh, actor, "event.checkin_sync_processed", fresh, {
                    "lease_id": lease["lease_id"], "station_version": station_version,
                    "operation_count": len(results), "outcomes": dict(sorted(counts.items())),
                })
                return payload
        except _PreparationRequired:
            # The preflight made no writes. Prepare outside the locks and retry.
            if prepare_private:
                raise
            prepare_private = True


def _operation_lock_key(operation_id):
    return int.from_bytes(sha256(operation_id.bytes).digest()[:4], "big", signed=True)


def _lock_operation(cursor, key):
    cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", [OPERATION_LOCK_NAMESPACE, key])


def _lock_operations(operation_ids):
    # Sort the actual keys so even a hash collision cannot invert lock order.
    if operation_ids:
        with connection.cursor() as cursor:
            for key in sorted({_operation_lock_key(operation_id) for operation_id in operation_ids}):
                _lock_operation(cursor, key)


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
             intent="", used=None, prepared=True):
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
    if not prepared:
        raise _PreparationRequired()
    try:
        # Nested event writes reuse the batch boundary. Keep a savepoint for
        # per-scan refusals and globally unique UUID collisions that we catch.
        with transaction.atomic():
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
    except LendingRulesNotMet:  # the same, for staff who may not read the guest's rule (decision 2408)
        return {**base, "outcome": LENDING_RULES}
    except IntegrityError as exc:
        # Match the constraint without querying another tenant for the colliding row.
        if getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None) not in OPERATION_UNIQUE_NAMES:
            raise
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
