"""Admission for routes whose ordinary missing response is protocol-specific."""

from hashlib import sha256

from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response

from .http_tenant_public_links import PUBLIC_LEDGER_LINKS, refuse_missing_ledger_link
from apps.makerspaces.constants import KIOSK_FEATURE


STATION_PIN_ROUTES = frozenset({"event-check-in-station-session", "kiosk-station-session"})
STATION_ROUTES = STATION_PIN_ROUTES | frozenset({
    "event-check-in-station-roster", "event-check-in-station-sync", "event-check-in-station-badge",
    "event-check-in-station-badge-receipts",
})


def admits_station_pin(view, targets):
    """A valid PIN may see a lock notice without minting a session or auditing an attempt."""
    from apps.makerspaces.models import StationCredential
    from apps.makerspaces.platform import feature_enabled
    from apps.makerspaces.station_security import pin_matches

    request = view.request
    credential = StationCredential.objects.select_related("station__makerspace").filter(
        public_token=view.kwargs["public_token"], station__makerspace_id__in=targets,
    ).first()
    if credential is None or not credential.is_enabled:
        return False
    station = credential.station
    if request.resolver_match.url_name == "event-check-in-station-session":
        from apps.events.models import Event
        from apps.events.serializers_station import StationPinSerializer
        from apps.events.services_station import _pin_material, window_for
        from apps.events.views_checkin_station import _assert_station_csrf, _observed_event

        event = _observed_event(credential.public_token)
        if (event is None or event.makerspace_id != station.makerspace_id
                or event.status not in (Event.Status.PUBLISHED, Event.Status.COMPLETED)
                or not feature_enabled(station.makerspace, "events.offline_checkin")):
            return False
        window = window_for(event)
        if not window.opens_at <= timezone.now() <= window.closes_at:
            return False
        body = StationPinSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        _assert_station_csrf(request, event)
        material = _pin_material(event.pk, credential.version, body.validated_data["pin"])
    else:
        from apps.makerspaces.kiosk_station_services import KIOSK_KINDS, _pin_material
        from apps.makerspaces.station_serializers import KioskStationPinSerializer
        from apps.makerspaces.station_views_public import assert_station_csrf, permitted_operations

        if (station.kind not in KIOSK_KINDS or not feature_enabled(station.makerspace, KIOSK_FEATURE)
                or not permitted_operations(station.makerspace, station.kind)):
            return False
        body = KioskStationPinSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        if body.validated_data.get("makerspace_slug", station.makerspace.slug) != station.makerspace.slug:
            return False
        assert_station_csrf(request, station)
        material = _pin_material(station.pk, credential.version, body.validated_data["pin"])
    return pin_matches(material, credential.pin_digest)


# Member pages that answer a stranger `membership_required` for any number, missing or not. A paused space is
# refused before their view, so that refusal has to say the same (decision 2447).
MEMBERSHIP_REQUIRED_ROUTES = frozenset({
    "member-card", "member-card-photo", "member-card-preview", "member-profile", "member-profile-image",
    "member-profile-project-import", "member-activity", "member-allowances", "member-directory",
    "member-directory-detail", "member-skills-directory", "member-skills-suggestions", "member-space-projects",
    "member-collaborative-events",
    "member-collaborative-event-register",
})


# The same, for member pages whose own refusal carries the general wording.
PERMISSION_DENIED_ROUTES = frozenset({"member-machines", "member-machine-access", "member-machine-type-guide"})
#: Staff pages of one object: the space's own staff are told it is paused, only with the right the page needs.
STAFF_OBJECT_ROUTES = frozenset({"request-timeline", "admin-inventory-chain-of-custody"})


# Member pages whose paused-space answer to a stranger is a membership refusal. The space's own people are told it
# is paused instead: a paying member is never asked to join because the operator paused the space.
PAUSED_MEMBER_READS = MEMBERSHIP_REQUIRED_ROUTES | PERMISSION_DENIED_ROUTES | {
    "member-event-calendar", "member-event-calendar-feed", "member-refund-suggestion", "events-programme-member-my-prizes",
    "to-buy-counts",
} | STAFF_OBJECT_ROUTES


#: The same pages that only take a write.
PAUSED_MEMBER_WRITES = frozenset({
    "member-card-photo", "member-profile-image", "member-profile-project-import", "member-collaborative-event-register",
})


def paused_member_route(name, method):
    return name in (PAUSED_MEMBER_READS if method in {"GET", "HEAD"} else PAUSED_MEMBER_WRITES)


def may_read_paused(name, actor, targets):
    """A staff page's paused notice needs the page's own right; without it the object looks missing."""
    if name not in STAFF_OBJECT_ROUTES:
        return True
    from apps.accounts import rbac
    from apps.accounts.platform_authority import is_platform_superadmin
    from apps.accounts.rbac_memberships import _membership_for

    return is_platform_superadmin(actor) or all(
        rbac.Action.VIEW_AUDIT in rbac.actions_for_membership(_membership_for(actor, target)) for target in targets)


def missing_answer(view, match, missing, *, paused):
    """What a refused address answers: for a paused object's read, whatever the view itself says for no object.

    Only where the address selects the object and that id was replaced: then the answer is, by construction, the
    one a missing object gets, for every caller.
    """
    from apps.tenant_migration.http_tenant_resolution import declaration_for
    from apps.tenant_migration.locked_targets import refuse_missing_target

    declaration = declaration_for(match, view.request.method)
    if (paused and view.request.method in {"GET", "HEAD"} and declaration is not None
            and declaration.resolver in {"object", "origin"} and missing.captured_kwargs != match.captured_kwargs):
        return getattr(view, view.request.method.lower())(view.request, *view.args, **view.kwargs)
    return refuse_missing_target(view, match.url_name)


def missing_protocol_response(view, name):
    request = view.request
    if name == "to-buy-counts":  # zeros, as for any space outside the caller's scope
        from apps.procurement.models import ToBuyItem

        return Response({"total": 0, "status_counts": dict.fromkeys(ToBuyItem.Status.values, 0)})
    if name in MEMBERSHIP_REQUIRED_ROUTES:
        from apps.presence.guard import MemberPresenceRequired

        return view.handle_exception(MemberPresenceRequired())
    if name == "events-programme-admin-prize-claim-reveal" and request.method == "POST":
        view.require_reveal_session(request)
    if name in PERMISSION_DENIED_ROUTES:
        raise PermissionDenied()
    if name in {"member-event-calendar", "member-event-calendar-feed"} and request.method in {"GET", "HEAD"}:
        raise PermissionDenied(gettext("Active membership is required."))  # the feed's writes answer "not found"
    if name == "member-refund-suggestion":
        raise PermissionDenied(gettext("An active membership or an existing charge is required."))
    if name == "admin-event-stage-file-download":
        from apps.events.contributions.errors import ProgrammeError

        raise ProgrammeError("not_found", gettext("Not found."), status=404)
    if name == "public-inventory-detail":
        raise NotFound(gettext("Item not found."))
    if name == "report-export-job-download" and request.method == "POST":
        from apps.operations.report_download_ticket import invalid_ticket

        raise invalid_ticket()  # what a real space says to a caller without a ticket
    if name == "notification-media":
        raise NotFound(gettext("Document unavailable."))
    if name in PUBLIC_LEDGER_LINKS:
        refuse_missing_ledger_link(name)
    if name in {"qr-resolve", "qr-scan"} and request.method == "POST":
        from apps.boxes.serializers import QrResolveSerializer, QrScanSerializer

        serializer = QrScanSerializer if name == "qr-scan" else QrResolveSerializer
        serializer(data=request.data).is_valid(raise_exception=True)
    if name == "member-personal-calendar-feed":
        from apps.events.views_calendar_feeds_r2 import personal_calendar_unavailable

        raise personal_calendar_unavailable()
    if name == "email-bounce-webhook":
        from apps.integrations.views_bounce import invalid_webhook_signature

        raise invalid_webhook_signature()
    if name in {"notification-slack-inbound", "notification-mattermost-inbound", "notification-discord-inbound"}:
        return view.oversized_payload(request) or view.refused()
    if name in {"notification-slack-oauth", "notification-mattermost-oauth", "notification-discord-oauth"}:
        from apps.integrations.notification_slack_views import oauth_state_refusal

        if request.method == "POST":
            _ = request.data  # Match the callback's DRF parser before concealing the target.
        raise oauth_state_refusal()
    if name == "admin-user-reset-password":
        from apps.accounts.models import User
        from apps.admin_api.services_user_access import _target_for_reset

        actor = request.user
        _target_for_reset(actor, view.kwargs["pk"], actor.is_superuser or actor.role == User.Role.SUPERADMIN)
    if name == "admin-api-key-requests" and request.method == "POST":
        view.get_serializer(data=request.data).is_valid(raise_exception=True)
    if name == "auth-oauth-consent":
        _refuse_oauth_consent(request)
    if name in {"wallet-apple-pass", "wallet-apple-registration"}:
        # Apple Wallet expects an empty 401 for an unknown pass.
        return Response(status=401)
    if name == "kiosk-station-session":
        from apps.makerspaces.kiosk_station_services import STATION_REFUSAL
        from apps.makerspaces.station_serializers import KioskStationPinSerializer

        if request.method == "POST":
            KioskStationPinSerializer(data=request.data).is_valid(raise_exception=True)
        raise PermissionDenied(STATION_REFUSAL)
    if name in STATION_ROUTES:
        from apps.events.serializers_station import StationPinSerializer
        from apps.events.services_station import STATION_REFUSAL

        if name == "event-check-in-station-session" and request.method == "POST":
            StationPinSerializer(data=request.data).is_valid(raise_exception=True)
        raise PermissionDenied(STATION_REFUSAL)
    if name == "auth-staff-invitation-accept":
        from apps.accounts.staff_invitation_acceptance import GENERIC_ERROR

        view.get_serializer(data=request.data).is_valid(raise_exception=True)
        raise ValidationError({"detail": GENERIC_ERROR})
    if name in {"device-staff-grant", "device-event-grant"}:
        from apps.accounts.views_device_event import DeviceEventGrantSerializer, EventRoleRequired
        from apps.accounts.views_device_staff import DeviceStaffGrantSerializer, StaffAccessRequired, _reject_browser_headers

        _reject_browser_headers(request)
        if name == "device-staff-grant":
            DeviceStaffGrantSerializer(data=request.data).is_valid(raise_exception=True)
            raise StaffAccessRequired()
        DeviceEventGrantSerializer(data=request.data).is_valid(raise_exception=True)
        raise EventRoleRequired()
    if name == "booking-staff-invite-redeem":
        from apps.bookings.views_staff_grants import BookingStaffGrantRedeemSerializer

        BookingStaffGrantRedeemSerializer(data=request.data).is_valid(raise_exception=True)
        raise NotFound(gettext("Invitation not found."))
    if name == "member-event-speaker-claim":
        from apps.events.views_speakers import SpeakerClaimInputSerializer

        SpeakerClaimInputSerializer(data=request.data).is_valid(raise_exception=True)
        raise NotFound(gettext("Speaker invitation not found."))
    if name == "member-ticket-claim":
        from apps.events.orders_claims import find_claim
        from apps.events.views_ticketing_claims import TicketClaimInputSerializer

        if request.method == "POST":
            TicketClaimInputSerializer(data=request.data).is_valid(raise_exception=True)
        find_claim("")  # Empty tokens take the ordinary invalid-link path without querying.
    if name == "member-ticket-transfer-accept":
        from apps.events.transfers import find_offer

        find_offer("")
    return None


def _refuse_oauth_consent(request):
    from apps.apiclients.views_oauth import _validated

    raw = request._request
    original = raw.GET
    query = original.copy()
    value = original.get("client_id", "")
    query["client_id"] = "missing-" + sha256(value.encode()).hexdigest()
    original_string = raw.META.get("QUERY_STRING", "")
    raw.GET, raw.META["QUERY_STRING"] = query, query.urlencode()
    try:
        _validated(request)
    finally:
        raw.GET, raw.META["QUERY_STRING"] = original, original_string
    raise NotFound()
