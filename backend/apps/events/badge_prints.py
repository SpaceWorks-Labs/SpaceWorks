"""Badge print receipts and the monthly print limit (parity E-B2).

A receipt is the append-only record that one badge was printed (desk, PIN station, offline desk or a bulk job).
Receipts are idempotent by `operation_id`, so a retrying or syncing device never double-counts. The
`event_badge_prints_monthly` limit (decision 284, default none) refuses only an online print START and a bulk
job; offline prints are never blocked and are counted when they sync, and issuing a card, a holder downloading
their own card and verification are never limited.
"""
from uuid import UUID

from django.utils import timezone

from .credentials.errors import ProgrammeConflict

from apps.audit import services as audit
from apps.makerspaces.platform import feature_enabled

from .models import EventIdCard, EventRegistration
from .models_badge_prints import EventBadgePrint
from .services_write_boundary import event_write

FEATURE = "events.badge_desk_print"
BATCH_MAX = 200
LIMIT_KEY = "event_badge_prints_monthly"


def desk_print_on(makerspace):
    from apps.card_designs.switches import event_cards_on
    return event_cards_on(makerspace) and feature_enabled(makerspace, FEATURE)


def require_desk_print(event):
    from apps.card_designs.switches import EVENT_CARDS, event_cards_on
    from apps.makerspaces.guards import feature_off
    if not event_cards_on(event.makerspace):
        raise feature_off(EVENT_CARDS, "This events feature is turned off.")
    if not feature_enabled(event.makerspace, FEATURE):
        raise feature_off(FEATURE, "This events feature is turned off.")


def check_print_start(event, adding=1):
    """Refuse an online print start or a bulk job once the space has used its monthly allowance."""
    from apps.card_designs.models import CardJob
    from apps.managed_hosting.extra_quotas import check_extra_quota
    from apps.managed_hosting.space_quotas import quota_limit

    if quota_limit(event.makerspace, LIMIT_KEY) is None:
        return
    reserved = CardJob.objects.filter(makerspace_id=event.makerspace_id, scope="event",
        state__in=("queued", "running"), params__receipts_on_success=True).values_list("total", flat=True)
    check_extra_quota(event.makerspace, LIMIT_KEY, adding=adding + sum(reserved))


def _uniform(values):
    values = {value for value in values if value}
    return values.pop() if len(values) == 1 else ("mixed" if values else "")


def offline_receipt_admission(event, *, actor, lease, source, session_id, station_version):
    from django.utils.translation import gettext
    from rest_framework.exceptions import PermissionDenied
    from apps.transaction_guards import in_domain_transaction
    from . import event_authority
    from .checkin_policy import require_lease_window, sync_is_open
    from .exceptions import CheckInLeaseExpired
    from .feature_gates import require_feature
    from .services_preflight import fresh_actor
    from .services_station import credential_for_event
    kind = "staff" if actor is not None else "station"
    if (lease.get("kind") != kind or lease.get("event_id") != event.pk
            or lease.get("makerspace_id") != event.makerspace_id
            or lease.get("actor_id") != (actor.pk if actor else None)
            or lease.get("lease_id") != str(session_id) or lease.get("station_version") != station_version
            or source != ("offline_sync" if actor is not None else "venue_station")):
        raise PermissionDenied(gettext("Check-in lease authority changed."))
    if actor is not None:
        event_authority.require(fresh_actor(actor), event, "check_in")
    else:
        credential = credential_for_event(event, lock=in_domain_transaction(), enabled=True)
        if credential is None or credential.version != station_version:
            raise PermissionDenied(gettext("Invalid station session."))
        from apps.makerspaces.models_station_leases import StationSessionRevocation
        if StationSessionRevocation.objects.filter(station_id=credential.station_id, session_id=session_id).exists():
            raise PermissionDenied(gettext("Invalid station session."))
    require_feature(event, "events.offline_checkin")
    require_lease_window(event, lease)
    if not sync_is_open(lease):
        raise CheckInLeaseExpired()


def receipt_admission(event, *, actor, method=None, source_revalidate=None):
    from rest_framework.exceptions import PermissionDenied
    from . import event_authority
    from .services_preflight import fresh_actor
    from .feature_gates import require_feature
    if source_revalidate is not None:
        source_revalidate(event)
    elif method in {"station", "offline"} or actor is None:
        # Anonymous credentials and offline leases need their addressed proof.
        raise PermissionDenied()
    else:
        permission = "edit_details" if method == "bulk" else "check_in"
        event_authority.require(fresh_actor(actor), event, permission)
    if method == "bulk":
        require_feature(event, "events.id_cards")
    else:
        require_desk_print(event)


@event_write(permission=False)
def record_receipts(event, receipts, *, actor=None, method=None, source_revalidate=None):
    """-> (recorded, duplicates). `receipts` are validated dicts: operation_id, registration_id, printed_at, and
    optionally method, stock and role. Rows for another event's registrations are ignored (never an error that
    reveals them); identical operation intent counts as a duplicate, changed intent conflicts."""
    receipts = list(receipts)[:BATCH_MAX]
    known = {row.operation_id: row for row in EventBadgePrint.objects.filter(
        event=event, operation_id__in=[item["operation_id"] for item in receipts])}
    registrations = set(EventRegistration.objects.filter(
        event=event, pk__in=[item["registration_id"] for item in receipts]).values_list("pk", flat=True))
    cards = dict(EventIdCard.objects.filter(
        event=event, registration_id__in=registrations, status=EventIdCard.Status.ACTIVE).values_list(
        "registration_id", "pk"))
    fresh = []
    for item in receipts:
        operation_id = UUID(str(item["operation_id"]))
        prior = known.get(operation_id)
        intent = (item["registration_id"], method or item.get("method") or EventBadgePrint.Method.DESK,
                  (item.get("stock") or "")[:32], (item.get("role") or "")[:12],
                  item.get("printed_at") or (prior.printed_at if prior else timezone.now()))
        if prior is not None:
            if intent != (prior.registration_id, prior.method, prior.stock, prior.role, prior.printed_at):
                raise ProgrammeConflict(code="operation_conflict")
            continue
        if item["registration_id"] not in registrations:
            continue
        row = EventBadgePrint(
            makerspace_id=event.makerspace_id, event=event, registration_id=item["registration_id"],
            card_id=cards.get(item["registration_id"]), actor=actor,
            method=intent[1], stock=intent[2], role=intent[3], operation_id=operation_id, printed_at=intent[4])
        known[operation_id] = row
        fresh.append(row)
    if fresh:
        EventBadgePrint.objects.bulk_create(fresh)
        audit.record(actor, "event_badge.printed", makerspace=event.makerspace, target=event,
                     meta={"count": len(fresh), "method": _uniform(row.method for row in fresh),
                           "stock": _uniform(row.stock for row in fresh), "role": _uniform(row.role for row in fresh)})
    return len(fresh), len(receipts) - len(fresh)


def record_bulk(event, actor, *, job):
    """Append one receipt per rendered card inside the successful job commit."""
    from uuid import uuid5

    namespace = UUID(job.params["print_receipt_namespace"])
    roles = {row["id"]: row["role"] for row in job.params["rendered_cards"]}
    cards = EventIdCard.objects.filter(event=event, makerspace_id=event.makerspace_id, pk__in=roles)
    intents = {card.pk: uuid5(namespace, str(card.pk)) for card in cards}
    known = set(EventBadgePrint.objects.filter(event=event, operation_id__in=intents.values())
                .values_list("operation_id", flat=True))
    now = timezone.now()
    fresh = [EventBadgePrint(makerspace_id=event.makerspace_id, event=event, registration_id=card.registration_id,
        card=card, actor=actor, method=EventBadgePrint.Method.BULK, role=roles[card.pk],
        operation_id=intents[card.pk], printed_at=now) for card in cards if intents[card.pk] not in known]
    if fresh:
        EventBadgePrint.objects.bulk_create(fresh)
        audit.record(actor, "event_badge.printed", makerspace=event.makerspace, target=event,
                     meta={"count": len(fresh), "method": EventBadgePrint.Method.BULK, "job_id": job.pk,
                           "stock": "", "role": _uniform(row.role for row in fresh)})
