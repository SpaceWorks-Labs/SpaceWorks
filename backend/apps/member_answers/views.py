"""Member routes of the "complete your details" task (decision 10).

`GET/PUT /api/v1/member/makerspaces/<id>/details` -- the signed-in member's OWN membership only (404 for another
space or person, the same answer as an unknown space). 404 while `membership.member_answers` is off.
"""
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.accounts.account_kind_guards import require_member_account
from apps.accounts.models import User
from apps.accounts.schemas_self_service import ACCOUNT_ERRORS as ERRORS
from apps.constants import PRIVATE_NO_STORE
from apps.core.input_bounds import MaxItemsValidator
from apps.makerspaces.guards import require_module
from apps.makerspaces.membership_features import membership_feature_on, require_membership_feature
from apps.makerspaces.models import MakerspaceMembership
from apps.member_answers import completeness, services

STATUS = inline_serializer("MemberDetailsStatus", {
    "complete": serializers.BooleanField(),
    "blocking": serializers.BooleanField(help_text="The space holds incomplete members at this page."),
    "missing": inline_serializer("MemberDetailsMissing", {
        "id": serializers.CharField(), "label": serializers.CharField(), "type": serializers.CharField()}, many=True),
    "application_schema": serializers.JSONField(allow_null=True),
    "answers": serializers.JSONField(help_text="Question id -> the answer already on file."),
})


class DetailsSerializer(serializers.Serializer):
    answers = serializers.JSONField(validators=[MaxItemsValidator(200)])


def own_details_membership(user, makerspace_id):
    require_member_account(user)
    if (not user.is_active or user.access_status != User.AccessStatus.ACTIVE
            or user.is_walk_in or user.is_tenant_dump_stub):
        raise PermissionDenied(gettext("An active member account is required."))
    rows = rbac.scope_by_makerspace(user, MakerspaceMembership.objects.all())
    membership = get_object_or_404(rows.select_related("makerspace"), user=user, makerspace_id=makerspace_id,
                                   status="active")
    require_module(membership.makerspace, "membership")
    require_membership_feature(membership.makerspace, "member_answers")
    return membership


def payload(membership, *, status=None):
    if status is None:
        status = completeness.member_status(membership)
    return {"complete": status["complete"],
            "blocking": bool(not status["complete"] and membership_feature_on(membership.makerspace,
                                                                              "details_gate_access")),
            "missing": status["missing"], "application_schema": status["schema"], "answers": status["answers"]}


class MemberDetailsView(APIView):
    permission_classes = [IsAuthenticated]

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = PRIVATE_NO_STORE
        return response

    @extend_schema(tags=["Member account"], summary="What my makerspace still needs from me",
                   description="Compares the answers on file with the questions the space's join form currently "
                               "requires. `missing` lists the required questions without an answer; "
                               "`application_schema` is the form to show and `answers` pre-fill it.",
                   request=None, responses={200: STATUS, **ERRORS})
    def get(self, request, makerspace_id):
        return Response(payload(own_details_membership(request.user, makerspace_id)))

    @extend_schema(tags=["Member account"], summary="Complete my details",
                   description="Sends the answers for the whole current form. Validated like the join form; audited "
                               "as membership.answers_changed (changed question keys only, never a value).",
                   request=DetailsSerializer, responses={200: STATUS, **ERRORS})
    def put(self, request, makerspace_id):
        membership = own_details_membership(request.user, makerspace_id)
        data = DetailsSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        status = services.save_details(request.user, membership, data.validated_data["answers"])
        return Response(payload(membership, status=status))
