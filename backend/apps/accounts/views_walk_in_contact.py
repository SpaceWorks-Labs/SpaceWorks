"""The page behind the loan-reminder link of a walk-in (decision 2133)."""
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from apps.accounts import walk_in_contact
from apps.constants import PRIVATE_NO_STORE
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.openapi_errors import errors


class WalkInContactThrottle(AnonRateThrottle):
    scope = "walk_in_contact"
    rate = "20/hour"


class WalkInContactConfirmSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=1024, write_only=True, help_text="The value after `#token=` in the mailed link.")


class WalkInContactConfirmedSerializer(serializers.Serializer):
    space = serializers.CharField(help_text="The name of the space that lends.")


class WalkInContactConfirmView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [WalkInContactThrottle]

    @extend_schema(
        tags=["Auth"], auth=[], summary="Confirm an address for loan reminders",
        description="Spends the link mailed to a person recorded at the desk. Loan receipts and reminders may then go "
                    "to that address. It makes no account and signs nobody in. One answer, `contact_link_invalid` "
                    "(400), covers a used, expired or outdated link.",
        request=WalkInContactConfirmSerializer,
        responses={200: WalkInContactConfirmedSerializer,
                   400: OpenApiResponse(ErrorSerializer, description="`contact_link_invalid`."), **errors(429)})
    def post(self, request):
        serializer = WalkInContactConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        response = Response({"space": walk_in_contact.confirm(serializer.validated_data["token"])})
        response["Cache-Control"] = PRIVATE_NO_STORE
        response["Referrer-Policy"] = "no-referrer"
        return response
