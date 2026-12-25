from django.conf import settings
from rest_framework.exceptions import APIException

from apps.events import unit_scope
from apps.events.checkin_fingerprint import fingerprint, new_salt
from apps.events.models import EventRegistration
from apps.makerspaces.models import MakerspaceMembership, MakerspaceWaiver
from apps.makerspaces.waiver_state import acceptance_on_file_q


class RosterTooLarge(APIException):
    status_code = 413
    default_detail = "This roster is too large for offline storage."
    default_code = "roster_too_large"


def host_waiver_state(registration):
    if not MakerspaceWaiver.objects.filter(
        makerspace_id=registration.event.makerspace_id,
        is_active=True,
    ).exists():
        return "not_required"
    if registration.host_waiver_id:
        return "on_file"
    if registration.member_id and MakerspaceMembership.objects.filter(
        user_id=registration.member_id,
        makerspace_id=registration.event.makerspace_id,
    ).filter(acceptance_on_file_q()).exists():
        return "on_file"
    return "missing"


def _codes(code, *, named, salt):
    """The scannable code, or for a guest outside the downloader's unit only its fingerprint (decision 2330)."""
    if named:
        return {"checkin_token": code}
    return {"checkin_token": "", **({"checkin_fingerprint": fingerprint(salt, code)} if code else {})}


def minimum_roster(event, actor=None, *, salt=None):
    """The offline roster: confirmed registrants with a scannable code. While `events.badge_desk_print` is on it
    also carries v2-credential registrants (their live code travels inside the encrypted, lease-scoped blob, the
    same protection legacy tokens have) and each person's badge row, so a desk can print with the network down."""
    from .badge_prints import desk_print_on
    salt = salt or new_salt()
    badges = desk_print_on(event.makerspace)
    queryset = EventRegistration.objects.filter(event=event, status=EventRegistration.Status.REGISTERED)
    if not badges:
        queryset = queryset.filter(credential_mode="legacy")
    rows = list(queryset.select_related("event__makerspace").order_by("created_at", "id")[
        : settings.EVENT_CHECKIN_ROSTER_MAX + 1])
    if len(rows) > settings.EVENT_CHECKIN_ROSTER_MAX:
        raise RosterTooLarge()
    # Decisions 2237, 2330: outside a unit-limited downloader's unit a row lets a scan match: no name and no code.
    allowed = None if actor is None else unit_scope.allowed_ids(actor, event.makerspace_id)
    named = lambda row: allowed is None or row.member_id in allowed
    if not badges:
        return [{"registration_id": row.pk, **_codes(str(row.checkin_token), named=named(row), salt=salt),
                 "name": row.name if named(row) else "", "host_waiver_state": host_waiver_state(row)}
                for row in rows]
    from . import badge_desk
    from .badge_credentials import current_checkin_payload
    badge_rows = {item["registration_id"]: item for item in badge_desk.rows(event, rows, with_payload=False)}
    result = []
    for row in rows:
        payload = current_checkin_payload(row)
        result.append({"registration_id": row.pk, **_codes(payload, named=named(row), salt=salt),
                       "name": row.name if named(row) else "", "host_waiver_state": host_waiver_state(row),
                       **({"checkin_payload": payload, "badge": badge_rows[row.pk]} if named(row) else {})})
    return result
