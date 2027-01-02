from django.utils import timezone
from rest_framework.exceptions import APIException

from apps.events.checkin_fingerprint import new_salt
from apps.events.checkin_policy import download_is_open
from apps.events.checkin_roster import minimum_roster
from apps.events.checkin_tokens import build_lease
from apps.events.models import Event
from apps.events.services_station import credential_for_event
from apps.makerspaces.guards import require_feature_locked
from .services_write_boundary import event_write


class RosterWindowClosed(APIException):
    status_code = 409
    default_detail = "The offline roster is unavailable outside the event check-in window."
    default_code = "outside_window"


def roster_admission(event, *, actor, kind, session_id=None, station_version=None, source_revalidate=None):
    from rest_framework.exceptions import PermissionDenied
    from apps.transaction_guards import in_domain_transaction
    from . import event_authority
    from .services_preflight import fresh_actor
    from .feature_gates import require_feature
    if source_revalidate is not None:
        source_revalidate(event)
    if kind == "staff" and actor is not None:
        event_authority.require(fresh_actor(actor), event, "check_in")
    elif kind == "station" and actor is None and session_id is not None:
        credential = credential_for_event(event, lock=in_domain_transaction(), enabled=True)
        if credential is None or credential.version != station_version:
            raise PermissionDenied()
    else:
        raise PermissionDenied()
    require_feature(event, "events.offline_checkin")


@event_write
def issue_roster(
    event,
    *,
    actor,
    kind,
    session_id=None,
    station_version=None,
    source_revalidate=None,
):
    from apps.events import services

    locked = services._locked_event(event.pk)
    roster_admission(locked, actor=actor, kind=kind, session_id=session_id,
                     station_version=station_version, source_revalidate=source_revalidate)
    locked.makerspace = require_feature_locked(
        locked.makerspace_id, "events.offline_checkin"
    )
    if locked.status not in (Event.Status.PUBLISHED, Event.Status.COMPLETED):
        raise RosterWindowClosed()
    if not download_is_open(locked):
        raise RosterWindowClosed()
    if kind == "station":
        credential = credential_for_event(locked, lock=True, enabled=True)
        if credential is None or credential.version != station_version:
            raise RosterWindowClosed()

    lease, lease_token = build_lease(
        locked,
        kind=kind,
        actor_id=actor.pk if actor is not None else None,
        session_id=session_id,
        station_version=station_version,
    )
    salt = new_salt()
    rows = minimum_roster(locked, actor, salt=salt)  # a station (no actor) is the door itself
    services._audit(
        locked,
        actor,
        "event.checkin_roster_downloaded",
        locked,
        {
            "lease_id": lease["lease_id"],
            "station_version": station_version,
            "registration_count": len(rows),
            "expires_at": lease["expires_at"],
        },
    )
    payload = {
        "lease_token": lease_token,
        "lease_id": lease["lease_id"],
        "server_time": timezone.now(),
        "issued_at": lease["issued_at"],
        "expires_at": lease["expires_at"],
        "scan_opens_at": lease["scan_opens_at"],
        "scan_closes_at": lease["scan_closes_at"],
        "sync_deadline": lease["sync_deadline"],
        "event": {
            "id": locked.pk,
            "title": locked.title,
            "starts_at": locked.starts_at,
            "ends_at": locked.ends_at,
        },
        "registrations": rows,
    }
    if any("checkin_fingerprint" in row for row in rows):
        payload["code_salt"] = salt
    from .badge_prints import desk_print_on
    if desk_print_on(locked.makerspace):
        from .badge_desk import design_bundle
        payload["badges"] = design_bundle(locked)
    return payload
