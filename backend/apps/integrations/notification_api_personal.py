from django.utils.translation import gettext
from apps.integrations.reminder_routing import lock_notification_makerspaces
from .notification_cutover import guarded
from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema, OpenApiParameter
from rest_framework.permissions import IsAuthenticated
from rest_framework.pagination import PageNumberPagination
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from apps.audit import services as audit
from .notification_personal_policy import selection_model
from .notification_api_errors import errors
from apps.tenant_migration.gate_runtime import tenant_write
from .models_endpoints import ChannelConfiguration, NotificationEndpoint, NotificationEndpointChallenge
from .notification_api_access import contract_space
from .notification_api_serializers import (
    ChallengeSerializer, ChallengeStartSerializer, EndpointSerializer, EndpointPageSerializer,
    PreferencesSerializer, ProofVerifySerializer, RevokedSerializer,
)
from .notification_resolution import policy_rows


class ProofThrottle(UserRateThrottle):
    rate = "20/hour"
    scope = "notification_endpoint_proof"


class EndpointListView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=["Personal notification contract"], summary="List my connected endpoints", parameters=[OpenApiParameter("page", int),
                   OpenApiParameter("oauth_state", str, description="Resolve this account's live signed OAuth return state.")],
                   responses={200: EndpointPageSerializer, **errors(400, 401, 403, 404)})
    def get(self, request, makerspace_id):
        space = contract_space(request.user, makerspace_id)
        rows = policy_rows(NotificationEndpoint, space).filter(user=request.user).select_related("configuration")
        paginator = PageNumberPagination()
        paginator.page_size = 24
        page = paginator.paginate_queryset(rows.order_by("-created_at", "-pk"), request, view=self)
        response = paginator.get_paginated_response(EndpointSerializer(page, many=True).data)
        if "oauth_state" in request.query_params:
            from .notification_oauth_verification import oauth_return
            state = request.query_params["oauth_state"]
            if not 1 <= len(state) <= 512:
                raise ValidationError({"proof": gettext("Invalid OAuth state.")})
            from .notification_api_serializers import OAuthReturnSerializer
            response.data["oauth_return"] = OAuthReturnSerializer(oauth_return(space, request.user, state)).data
        return response


class EndpointStartView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ProofThrottle]

    @extend_schema(tags=["Personal notification contract"], summary="Start connecting an endpoint", request=ChallengeStartSerializer,
                   responses={201: ChallengeSerializer, **errors(400, 401, 403, 404, 429, 423, 503)})
    def post(self, request, makerspace_id):
        space = contract_space(request.user, makerspace_id)
        serializer = ChallengeStartSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        config = get_object_or_404(policy_rows(ChannelConfiguration, space), channel=data["channel"])
        from .notification_proofs import start
        challenge, result = start(request.user, config, data["consent_version"], phone_number=data.get("phone_number", ""))
        from .notification_oauth_verification import OAUTH_CHANNELS
        if config.channel in OAUTH_CHANNELS:
            from urllib.parse import parse_qs, urlsplit
            result["oauth_state"] = parse_qs(urlsplit(result["connect_url"]).query)["state"][0]
        # Providers may return only the documented fields, never their raw response.
        return Response(ChallengeSerializer({"challenge_id": challenge.pk, "expires_at": challenge.expires_at,
            **{key: result[key] for key in ("connect_url", "instructions", "oauth_state") if key in result}}).data, status=201)


class EndpointVerifyView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ProofThrottle]

    @extend_schema(tags=["Personal notification contract"], summary="Finish connecting an endpoint", request=ProofVerifySerializer,
                   responses={200: EndpointSerializer, **errors(400, 401, 403, 404, 429, 423, 503)},
                   description="OAuth providers require code and state from the frontend redirect, bound to this signed-in account and challenge. OAuth completion is single-use; destination IDs are never accepted.")
    def post(self, request, makerspace_id, challenge_id):
        space = contract_space(request.user, makerspace_id)
        serializer = ProofVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        challenge = get_object_or_404(policy_rows(NotificationEndpointChallenge, space), pk=challenge_id, user=request.user)
        from .notification_oauth_verification import OAUTH_CHANNELS, verify_oauth
        if challenge.configuration.channel in OAUTH_CHANNELS:
            return Response(EndpointSerializer(verify_oauth(challenge, request)).data)
        if challenge.consumed_at and challenge.endpoint_id:
            endpoint = challenge.endpoint
            config = challenge.configuration
            if (endpoint.revoked_at or endpoint.verification_state != "verified"
                    or endpoint.integration_generation != config.generation):
                raise ValidationError({"proof": gettext("This connection is no longer valid.")})
            # A signed inbound proof may already have consumed the challenge. The
            # browser can acknowledge its own proven result without supplying IDs.
            return Response(EndpointSerializer(endpoint).data)
        from .notification_proofs import verified_callback
        endpoint = verified_callback(challenge.configuration, request, expected_user_id=request.user.pk,
                                     expected_challenge_id=challenge.pk)
        return Response(EndpointSerializer(endpoint).data)


class EndpointRevokeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=["Personal notification contract"], summary="Disconnect an endpoint", request=None,
                   responses={200: RevokedSerializer, **errors(400, 401, 403, 404, 423, 503)})
    @guarded(mutation=True)
    def delete(self, request, makerspace_id, pk):
        space = contract_space(request.user, makerspace_id)
        endpoint = get_object_or_404(policy_rows(NotificationEndpoint, space), pk=pk, user=request.user)
        from .notification_proofs import revoke
        with tenant_write(space.pk), transaction.atomic():
            revoke(endpoint, actor=request.user)
        return Response({"revoked": True})


class PersonalSelectionView(APIView):
    permission_classes = [IsAuthenticated]

    def response(self, space, user):
        from types import SimpleNamespace
        from .notification_enums import NotificationFeature
        from .notification_resolution import selected_policy
        from .notification_availability import available_channels
        opted_out = {}
        if selection_model() is not None:
            from apps.notifications.models_inbox import MemberNotificationPreference

            rows = policy_rows(MemberNotificationPreference, space).filter(user=user, enabled=False)
            for category, channel in rows.values_list("feature", "channel"):
                opted_out.setdefault(category, set()).add(channel)
        preferences = []
        for category in NotificationFeature.values:
            channels, fallback = selected_policy(SimpleNamespace(source_kind="", makerspace=space, recipient=user,
                recipient_id=user.pk, makerspace_id=space.pk, feature=category))
            disabled = opted_out.get(category, set())
            preferences.append({"category": category, "channels": [channel for channel in channels if channel not in disabled],
                                "email_fallback": fallback and "email" not in disabled,
                                "available_channels": available_channels(space, category)})
            from .notification_event_preferences import choices
            from .notification_personal_policy import preference_for
            saved = preference_for(space, user, category)
            preferences[-1].update(events=choices(space, user, category),
                                    event_overrides=getattr(saved, "event_overrides", {}) if saved else {},
                                    quiet_hours=getattr(saved, "quiet_hours", {}) if saved else {})
        from .notification_event_preferences import platform_choices
        return Response({"preferences": preferences, "platform_events": platform_choices(user)})

    @extend_schema(tags=["Personal notification contract"], summary="Read my notification choices", responses={200: PreferencesSerializer, **errors(400, 401, 403, 404)})
    def get(self, request, makerspace_id):
        return self.response(contract_space(request.user, makerspace_id), request.user)

    @extend_schema(tags=["Personal notification contract"], summary="Save my notification choices", request=PreferencesSerializer,
                   description="Replace selections for supplied categories only. Optional event_overrides are category-bound booleans; required email cannot be disabled. Omitted overrides remain saved. Versioned support readback declares reviewed media and unavailable-channel reasons, without promising source or endpoint eligibility. platform_preferences changes only optional authority events; security, governance and hosting routes are read-only. Choices never enable a disabled channel or remove consent/suppression checks.",
                   responses={200: PreferencesSerializer, **errors(400, 401, 403, 404, 423, 503)})
    @guarded(mutation=True)
    def put(self, request, makerspace_id):
        NotificationPreference = selection_model()
        if NotificationPreference is None:
            raise ValidationError(gettext("Category preferences are unavailable."))
        space = contract_space(request.user, makerspace_id)
        serializer = PreferencesSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        preferences = serializer.validated_data["preferences"]
        from .notification_availability import available_channels
        for preference in preferences:
            if set(preference["channels"]) - set(available_channels(space, preference["category"])):
                raise ValidationError({"channels": gettext("Choose channels enabled by this makerspace for the category.")})
        with tenant_write(space.pk), transaction.atomic():
            lock_notification_makerspaces((space.pk,), role="write")
            # Replace supplied categories only; absence is neither opt-out nor reset.
            from apps.notifications.models_inbox import MemberNotificationPreference
            for preference in sorted(preferences, key=lambda item: item["category"]):
                # Only this explicit user write may lift a legacy opt-out.
                # Conversion and ordinary reads continue to intersect both stores.
                enabled = set(preference["channels"])
                if preference["email_fallback"]:
                    enabled.add("email")
                MemberNotificationPreference.objects.filter(
                    makerspace=space, user=request.user, feature=preference["category"],
                    channel__in=enabled, enabled=False,
                ).update(enabled=True)
                policy_rows(NotificationPreference, space).update_or_create(
                    makerspace=space, user=request.user, category=preference["category"],
                    defaults={key: preference[key] for key in ("channels", "email_fallback", "event_overrides", "quiet_hours") if key in preference})
            if "platform_preferences" in serializer.validated_data:
                from apps.accounts.models import User
                locked = User.objects.select_for_update().get(pk=request.user.pk)
                locked.optional_notice_events = {**locked.optional_notice_events,
                    **serializer.validated_data["platform_preferences"]}
                locked.save(update_fields=["optional_notice_events"])
                request.user.optional_notice_events = locked.optional_notice_events
            changed_quiet = [preference["category"] for preference in preferences if "quiet_hours" in preference]
            if changed_quiet:
                from .notification_personal_quiet import release
                release(space, user_id=request.user.pk, categories=changed_quiet)
            audit.record(request.user, "notification.channel_preferences_updated", makerspace=space,
                         target=space, meta={"categories": [p["category"] for p in preferences],
                             "platform_events": sorted(serializer.validated_data.get("platform_preferences", {}))})
        return self.response(space, request.user)
