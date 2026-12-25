"""Member self-service for a renewal the plan asks them to re-confirm (FEAT-RENEWAL).

Own active membership only (`own_active_membership` scopes through rbac; decision 2126: no self-service feature needed).
The answers are written through the audited answers path: the audit entry holds the changed
field keys, never a value.
"""
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from django.utils.translation import gettext
from apps.accounts.schemas_self_service import ACCOUNT_ERRORS as ERRORS
from apps.core.input_bounds import MaxItemsValidator
from apps.evidence.responses import storage_unavailable_response
from apps.evidence.storage import StorageUnavailable
from apps.makerspaces import membership_renewal_conditions as conditions
from apps.makerspaces.self_service_access import own_active_membership
from apps.makerspaces.throttles import MemberImagePresignThrottle

STATUS = inline_serializer("MemberRenewalStatus", {
    "term_id": serializers.IntegerField(), "plan_name": serializers.CharField(),
    "ends_at": serializers.DateTimeField(), "target_plan_name": serializers.CharField(),
    "waiting_for": serializers.ChoiceField(choices=["staff_approval", "you"], allow_null=True),
    "asks_answers": serializers.BooleanField(), "asks_photo": serializers.BooleanField(),
    "details_incomplete": serializers.BooleanField(
        help_text="A required question on the join form has no answer yet; complete your details first."),
    "ask_staff": serializers.BooleanField(
        help_text="The plan asks for details but no application is on file: only staff can renew this membership."),
    "application_schema": serializers.JSONField(allow_null=True),
    "payment_mode": serializers.ChoiceField(choices=["free", "online_or_hand", "hand_only"]),
    "payment_instructions": serializers.CharField(allow_blank=True),
    "renewal_payment_id": serializers.IntegerField(allow_null=True),
})


class RenewalConfirmSerializer(serializers.Serializer):
    answers = serializers.JSONField(required=False, allow_null=True, validators=[MaxItemsValidator(200)])
    photo = serializers.JSONField(required=False, allow_null=True)


class RenewalPhotoPresignSerializer(serializers.Serializer):
    content_type = serializers.CharField(max_length=100)
    size = serializers.IntegerField(required=False, min_value=1, max_value=20_000_000)


class MemberRenewalView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=["Member account"], summary="What my renewal still needs",
                   description="The current term's renewal state: whether it waits for staff approval or for you, "
                               "what to re-confirm, the plan it renews into, and (for plans paid in hand) the "
                               "payment instructions. `null` when there is no open term.",
                   request=None, responses={200: STATUS, **ERRORS})
    def get(self, request, makerspace_id):
        membership = own_active_membership(request.user, makerspace_id)
        return Response(conditions.renewal_status(membership))

    @extend_schema(tags=["Member account"], summary="Re-confirm my details for renewal",
                   description="Sends the application answers and/or the uploaded photo the plan asks for. "
                               "Audited as membership.renewal_reconfirmed and membership.answers_changed "
                               "(changed field keys only).",
                   request=RenewalConfirmSerializer, responses={200: STATUS, **ERRORS})
    def post(self, request, makerspace_id):
        membership = own_active_membership(request.user, makerspace_id)
        data = RenewalConfirmSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        conditions.confirm_renewal(request.user, membership, answers=data.validated_data.get("answers"),
                                   photo=data.validated_data.get("photo"))
        return Response(conditions.renewal_status(membership))


class MemberRenewalPhotoPresignView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [MemberImagePresignThrottle]

    @extend_schema(tags=["Member account"], summary="Upload URL for the renewal photo",
                   request=RenewalPhotoPresignSerializer,
                   responses={200: inline_serializer("MemberRenewalPhotoPresign", {
                       "object_key": serializers.CharField(), "content_type": serializers.CharField(),
                       "url": serializers.CharField(required=False)}), **ERRORS})
    def post(self, request, makerspace_id):
        membership = own_active_membership(request.user, makerspace_id)
        data = RenewalPhotoPresignSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        term = conditions.current_term(membership)
        if term is None or not term.plan.renewal_reask_photo:
            return Response({"detail": gettext("Your plan does not ask for a renewal photo.")}, status=400)
        try:
            payload = conditions.presign_photo(membership.makerspace, data.validated_data["content_type"],
                                               size=data.validated_data.get("size"))
        except StorageUnavailable:
            return storage_unavailable_response()
        return Response(payload)
