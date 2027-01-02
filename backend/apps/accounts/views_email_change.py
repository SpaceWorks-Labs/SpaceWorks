"""Change the e-mail address of one's own account (decision 2263d). Nobody can do it for someone else."""

from collections.abc import Mapping

from django.utils.translation import gettext
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from apps.accounts import email_change
from apps.accounts.audit_events import fingerprint
from apps.accounts.auth_cookies import clear_refresh_cookies
from apps.accounts.reauthentication import binding, require_recent_reauth
from apps.constants import PRIVATE_NO_STORE
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.openapi_errors import errors

ERRORS = errors(401, 403, 429)


class EmailChangeThrottle(SimpleRateThrottle):
    scope = "email_change"
    rate = "10/hour"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": request.user.pk}


class EmailChangeAddressThrottle(SimpleRateThrottle):
    """Per address, so many accounts together cannot flood one mailbox. Keyed on a fingerprint, never the address."""

    scope = "email_change_address"
    rate = "5/hour"

    def get_cache_key(self, request, view):
        raw = request.data.get("email") if isinstance(request.data, Mapping) else None
        if not isinstance(raw, str) or not raw.strip():
            return None
        return self.cache_format % {"scope": self.scope, "ident": fingerprint(raw)}


class EmailChangeRequestSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254, help_text="The new address.")


class EmailChangeRequestedSerializer(serializers.Serializer):
    detail = serializers.CharField()


class EmailChangeConfirmSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=1024, write_only=True,
                                  help_text="The value after `#token=` in the link sent to the new address.")


class EmailChangedSerializer(serializers.Serializer):
    email = serializers.EmailField(help_text="The address the account now has.")
    signed_out = serializers.BooleanField(help_text="Always true: every session has ended, this one too.")


def _private(response):
    response["Cache-Control"] = PRIVATE_NO_STORE
    response["Referrer-Policy"] = "no-referrer"
    return response


class EmailChangeView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [EmailChangeThrottle, EmailChangeAddressThrottle]

    @extend_schema(
        tags=["Auth"], summary="Ask to change my account's e-mail address",
        description=("Needs recent re-authentication (`recent_reauth_required`). Mails a link to the new address that "
                     "works for one hour; the account keeps its address until the link is confirmed. An address that "
                     "another account already uses gets the same answer here and a note by e-mail instead of a link."),
        request=EmailChangeRequestSerializer,
        responses={200: EmailChangeRequestedSerializer,
                   400: OpenApiResponse(description="Not an address, or already the address of this account."),
                   503: OpenApiResponse(ErrorSerializer, description="`email_unavailable`."), **ERRORS})
    def post(self, request):
        require_recent_reauth(request)
        serializer = EmailChangeRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email_change.request_change(request.user, serializer.validated_data["email"])
        return _private(Response({"detail": gettext(
            "We sent an e-mail to that address. Your address changes when you open the link in it.")}))


class EmailChangeConfirmView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [EmailChangeThrottle]

    @extend_schema(
        tags=["Auth"], summary="Confirm my account's new e-mail address",
        description=("Takes the link's token from the same signed-in person who asked. The account gets the new, "
                     "verified address, every session ends (this one too), and the old address gets a security alert "
                     "whose \"This wasn't me\" link brings the old address back. One answer, "
                     "`email_change_link_invalid` (400), covers every link that no longer works."),
        request=EmailChangeConfirmSerializer,
        responses={200: EmailChangedSerializer,
                   400: OpenApiResponse(ErrorSerializer, description="`email_change_link_invalid`."), **ERRORS})
    def post(self, request):
        binding(request)  # a person's own session, never a personal token or a connected app
        serializer = EmailChangeConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        address = email_change.confirm(request.user, serializer.validated_data["token"], request)
        response = _private(Response({"email": address, "signed_out": True}))
        clear_refresh_cookies(response, request=request)
        return response
