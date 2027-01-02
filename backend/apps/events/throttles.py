import hashlib

from rest_framework.throttling import SimpleRateThrottle

from apps.apiclients.throttling import ClientTierRateThrottle, MemberPrincipalRateThrottle
from apps.makerspaces.station_throttles import (
    StationActorThrottle,
    StationIpThrottle,
    StationSessionThrottle,
    StationTokenThrottle,
)

from .checkin_tokens import STATION_COOKIE_NAME, STATION_COOKIE_SALT


class CredentialRenderThrottle(SimpleRateThrottle):
    scope = "credential_render"
    rate = "30/hour"

    def get_cache_key(self, request, view):
        if not getattr(request.user, "is_authenticated", False):
            return None
        return self.cache_format % {"scope": self.scope, "ident": request.user.pk}


class CertificateArtworkThrottle(CredentialRenderThrottle):
    scope = "certificate_artwork"
    rate = "20/hour"


class SpeakerClaimThrottle(CredentialRenderThrottle):
    """Per account; claim tokens are 32 random bytes, this bounds guessing and replays."""
    scope = "event_speaker_claim"
    rate = "10/hour"


class AnswerChangeThrottle(MemberPrincipalRateThrottle):
    """Limits the change of a member's own answers, at the view's scope; reading them keeps the general limits."""

    def allow_request(self, request, view):
        return request.method != "PATCH" or super().allow_request(request, view)


class StaffAnswerChangeThrottle(CredentialRenderThrottle):
    """Corrections of other people's answers, per staff account; reading them keeps the general limits."""
    scope = "event_answer_correction"
    rate = "120/hour"

    def allow_request(self, request, view):
        return request.method != "PATCH" or super().allow_request(request, view)


class CollaborativeRegistrationThrottle(ClientTierRateThrottle):
    """New registrations share the create budget; repair retries get their own.

    The create scope is deliberately the SAME as `PublicEventRegistrationView`'s. Both
    resolve to DRF's `ScopedRateThrottle` cache key (authenticated user pk), so one member
    gets ONE budget across both routes -- which is what closes the bypass, since
    `_collaborative_events()` includes events hosted by the member's own space and the two
    routes therefore reach the same event. `MemberPrincipalRateThrottle` would emit a
    `member:<pk>` ident -- a different key -- and hand out the limit twice.

    But the create budget must never gate a REPAIR. DRF checks throttles in `initial()`,
    before `post()` runs, so a 429 never reaches the `DuplicateRegistration` handler where
    `_stamp_host_waiver` fixes a registration holding no acceptance -- and because the
    bucket is shared, the public route could exhaust it and strand the member at the door.

    Only the statuses that actually take that repair path qualify. A **CANCELLED** row does
    not: `services_registration.register()` REACTIVATES it as a fresh registration instead
    of raising `DuplicateRegistration`, so counting it as a retry would let a member cancel
    and re-register indefinitely on the larger budget -- the create limit bypassed by
    another route.
    """

    def allow_request(self, request, view):
        from apps.events.models import EventRegistration

        user = getattr(request, "user", None)
        repairable = False
        if getattr(user, "is_authenticated", False):
            repairable = (
                EventRegistration.objects.filter(
                    event_id=view.kwargs.get("pk"), member=user,
                )
                .exclude(status=EventRegistration.Status.CANCELLED)
                .exists()
            )
        # ScopedRateThrottle reads the scope off the VIEW at allow_request time, so the
        # selection has to be written there rather than onto this instance.
        view.throttle_scope = (
            "event_registration_retry" if repairable else "event_register"
        )
        return super().allow_request(request, view)


class EventCheckInResolveThrottle(SimpleRateThrottle):
    """Bound repeated resolve attempts by the authenticated staff principal.

    UUID4 entropy makes token enumeration infeasible. Authorization, event scoping,
    and a uniform 404 prevent a stolen token from becoming a cross-tenant oracle; this
    throttle bounds abuse rather than serving as the primary control.
    """

    scope = "event_checkin_resolve"

    def get_cache_key(self, request, view):
        if request.method != "POST":
            return None
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            return None
        return self.cache_format % {"scope": self.scope, "ident": user.pk}


class EventCalendarFeedTokenThrottle(SimpleRateThrottle):
    scope = "event_calendar_feed_token"

    def get_cache_key(self, request, view):
        raw_token = view.kwargs.get("raw_token", "")
        if not raw_token:
            return None
        digest = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        return self.cache_format % {"scope": self.scope, "ident": digest}


class EventCalendarFeedIpThrottle(SimpleRateThrottle):
    scope = "event_calendar_feed_ip"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class EventOfflineRosterThrottle(SimpleRateThrottle):
    scope = "event_offline_roster"

    def get_cache_key(self, request, view):
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            return None
        return self.cache_format % {"scope": self.scope, "ident": user.pk}


class EventOfflineSyncThrottle(EventOfflineRosterThrottle):
    scope = "event_offline_sync"


class EventStationPinTokenThrottle(StationTokenThrottle):
    scope = "event_station_pin_token"


class EventStationPinIpThrottle(StationIpThrottle):
    scope = "event_station_pin_ip"


class EventStationSessionThrottle(StationSessionThrottle):
    scope = "event_station_session"
    cookie_name = STATION_COOKIE_NAME
    cookie_salt = STATION_COOKIE_SALT


class EventStationRevealThrottle(StationActorThrottle):
    scope = "event_station_reveal"


class PublicFeedbackRateThrottle(ClientTierRateThrottle):
    """Reads and submissions get separate budgets on the public feedback route.

    The scope is chosen HERE rather than in a view-level `get_throttles()` override,
    because this is a pre-auth claim route: `claim_pre_auth_guard.validate_pre_auth_route`
    forbids overriding any DRF lifecycle hook on a route that runs before claim-token
    authentication, so that no per-request view mutation can happen ahead of the
    authenticator. `ScopedRateThrottle` reads `view.throttle_scope` inside `allow_request`,
    so setting it from the throttle keeps the exact same two budgets without that override.
    """

    def allow_request(self, request, view):
        view.throttle_scope = "public_read" if request.method == "GET" else "event_register"
        return super().allow_request(request, view)


class TicketShopThrottle(ClientTierRateThrottle):
    """Reading the ticket shop is an ordinary public read; trying access codes on it is guessing a credential."""

    def allow_request(self, request, view):
        view.throttle_scope = "event_access_code" if request.method == "POST" else "public_read"
        return super().allow_request(request, view)


class TicketShopCodeCallerThrottle(SimpleRateThrottle):
    """A registered API client's tier budget replaces `event_access_code` above, so codes sent through
    one are also counted per caller network at the access-code rate. Other requests are not counted here."""

    scope = "event_access_code"

    def get_cache_key(self, request, view):
        if request.method != "POST" or getattr(request, "api_client", None) is None:
            return None
        return self.cache_format % {"scope": self.scope, "ident": f"client-caller:{self.get_ident(request)}"}
