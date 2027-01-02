from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts.auth_cookies import assert_sign_in_origin, set_refresh_cookies
from apps.accounts.claim_sessions import attach_claim_context
from apps.accounts.claim_tokens import mint_claim_tokens
from apps.accounts.serializers import user_payload
from apps.accounts.serializers_claim import (
    ClaimRedemptionResponseSerializer,
    ClaimRedemptionSerializer,
)
from apps.accounts.services_claim import ClaimCodeError, consume_claim_code
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.makerspaces.lookup import get_public_makerspace
from apps.tenant_migration.gate_runtime import tenant_write


def _redeemer_ip(request):
    """The person's address, not the proxy's: resolved like every rate limit and IP rule."""
    from apps.accounts.ip_rules import parse_address
    from config.client_ip import get_throttle_client_ip
    return str(parse_address(get_throttle_client_ip(request)) or "0.0.0.0")


class ClaimRedemptionView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    # A claim code mints a member session, so it is a sign-in door like the others: platform IP
    # deny rules and automatic blocks apply before the code is even looked at (S-C).
    login_ip_guard = True
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "member_claim_redeem"

    @extend_schema(
        tags=["Auth"],
        summary="Redeem a staff-issued member claim code",
        auth=[],
        request=ClaimRedemptionSerializer,
        responses={
            200: ClaimRedemptionResponseSerializer,
            400: OpenApiResponse(ErrorSerializer, description="Invalid or expired claim code."),
            404: OpenApiResponse(description="Makerspace not found."),
            429: OpenApiResponse(description="Redemption rate limit exceeded."),
        },
    )
    def post(self, request):
        assert_sign_in_origin(request)
        serializer = ClaimRedemptionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        makerspace = get_public_makerspace(
            serializer.validated_data["makerspace_slug"]
        )
        refusal = None
        with tenant_write(makerspace.pk):
            # A refusal must COMMIT what the service recorded -- the refusal audit, the
            # failed-attempt counter and the lockout -- before it surfaces. Raising inside
            # tenant_write's transaction rolled all three back, so over HTTP a wrong code
            # left no trace and the brute-force limit never accumulated.
            try:
                claim = consume_claim_code(
                    serializer.validated_data["code"],
                    redemption_ip=_redeemer_ip(request),
                    makerspace_id=makerspace.pk,
                )
            except ClaimCodeError as exc:
                refusal = exc
            else:
                pair = mint_claim_tokens(claim)
                user = attach_claim_context(claim.membership.user, claim)
                response = Response(
                    {"access": pair.access,
                     "user": user_payload(user, request=request, session_authority="member")}
                )
                set_refresh_cookies(response, pair.refresh, request)
        if refusal is not None:
            raise refusal
        return response
