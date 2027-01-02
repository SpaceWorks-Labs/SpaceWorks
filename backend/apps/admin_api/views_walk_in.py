"""Front-desk creation of a person record for someone who holds no account.

Gated on `ISSUE_DIRECT_LOAN` rather than `MANAGE_MAKERSPACE`: naming the stranger at the
counter is the same front-desk act as handing them a tool, and both Space Manager and
Inventory Manager already hold it, as does any custom handover role. Requiring the
makerspace-wide action instead would mean the person who cannot complete a handout
without it has to call a manager to create the borrower first.

Deliberately **not** gated by a module. See `makerspaces.walk_in_services` for why: this
is the identity path an accounts-off deployment runs on, while person records and staff
RBAC remain core regardless of self-service enrolment settings.
"""

from django.utils.translation import gettext
from drf_spectacular.utils import OpenApiResponse, PolymorphicProxySerializer, extend_schema
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.accounts.account_names import refuse_reserved_text
from apps.admin_api.permissions import IsActiveStaff
from apps.admin_api.views_roles import ERRORS as ROLE_ERRORS
from apps.hardware_requests.direct_loan_serializers import DirectLoanMemberSerializer
from apps.hardware_requests.direct_loan_views import _makerspace_for_action, _require
from apps.makerspaces.walk_in_matching import PossibleDuplicate
from apps.makerspaces.walk_in_services import create_walk_in_member
from apps.makerspaces.serializers_admission import AdmissionRequestSerializer, PublicAdmissionSerializer
from apps.makerspaces.views_admission import public_admission_payload
from apps.makerspaces.models import MembershipRequest
from apps.makerspaces.membership_admission_settings import settings_for
from apps.makerspaces.platform import module_enabled
from apps.core.input_bounds import MaxItemsValidator

ERRORS = {**ROLE_ERRORS, 423: ROLE_ERRORS[400], 503: ROLE_ERRORS[400]}


class WalkInMemberCreateSerializer(serializers.Serializer):
    display_name = serializers.CharField(max_length=200, validators=[refuse_reserved_text])
    # Both optional: a walk-in may give only a name, and the record is worth having
    # anyway -- the Hard Rules need a named person on the handover, not a reachable one.
    email = serializers.EmailField(required=False, allow_blank=True, default="", max_length=254)
    phone = serializers.CharField(max_length=32, required=False, allow_blank=True, default="", validators=[refuse_reserved_text])
    application_answers = serializers.JSONField(required=False, allow_null=True, validators=[MaxItemsValidator(200)])


    existing_user_id = serializers.IntegerField(
        required=False, allow_null=True, min_value=1, max_value=9223372036854775807,
        help_text="Use this walk-in from the 409 `candidates` instead of making a new record.")
    another_person = serializers.BooleanField(
        required=False, default=False, help_text="Make a new record although the phone number is already known here.")


class WalkInCandidateSerializer(serializers.Serializer):
    user_id = serializers.IntegerField()
    display_name = serializers.CharField(help_text="The username when the caller may not read names.")


class PossibleDuplicateSerializer(serializers.Serializer):
    code = serializers.ChoiceField(choices=["possible_duplicate"])
    detail = serializers.CharField()
    candidates = WalkInCandidateSerializer(many=True)


class WalkInGuestPassOutcomeSerializer(serializers.Serializer):
    """Decision 223 (i): the walk-in got a guest pass for today, not a membership."""
    user_id = serializers.IntegerField(source="holder.id")
    display_name = serializers.CharField(source="holder.display_name")
    username = serializers.CharField(source="holder.username")
    is_walk_in = serializers.BooleanField(source="holder.is_walk_in")
    guest_pass_id = serializers.IntegerField(source="id")
    guest_pass_valid_until = serializers.DateTimeField(source="valid_until")
    waiver_accepted = serializers.SerializerMethodField()

    def get_waiver_accepted(self, obj) -> bool:
        return obj.accepted_waiver_id is not None


class WalkInAdmissionOutcomeSerializer(serializers.Serializer):
    user_id = serializers.IntegerField()
    display_name = serializers.CharField()
    username = serializers.CharField()
    admission_request = AdmissionRequestSerializer()


class WalkInMemberCreateView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Admin memberships"], summary="Read walk-in admission questions", responses={200: PublicAdmissionSerializer, **ERRORS})
    def get(self, request, makerspace_id):
        makerspace = _makerspace_for_action(request.user, rbac.Action.ISSUE_DIRECT_LOAN, makerspace_id)
        _require(request.user, rbac.Action.ISSUE_DIRECT_LOAN, makerspace.id)
        payload = public_admission_payload(makerspace)
        from apps.makerspaces.walk_in_services import walk_in_creates_guest_pass
        guest_pass = walk_in_creates_guest_pass(makerspace)
        if (not module_enabled(makerspace, "membership") or not settings_for(makerspace).configured
                or guest_pass):
            # The core legacy path immediately creates a borrower; dormant admission
            # settings must not make the client block that still-authorized action. In guest-pass mode
            # the walk-in gets a pass, not a membership, so closed joining does not apply either
            # (persona-fx-borrowers F3; the service skips ensure_join_allowed there).
            payload.update(join_mode="open", application_schema=None, default_plan=None,
                           payment_timing="after_activation")
            if guest_pass or not module_enabled(makerspace, "membership"):
                payload["joining_fee"] = 0  # nobody joins, so nobody owes it
        return Response(PublicAdmissionSerializer(payload).data)

    @extend_schema(
        tags=["Admin memberships"],
        summary="Create a walk-in member record",
        request=WalkInMemberCreateSerializer,
        responses={201: PolymorphicProxySerializer(component_name="WalkInAdmissionResult", serializers=[DirectLoanMemberSerializer, WalkInAdmissionOutcomeSerializer, WalkInGuestPassOutcomeSerializer], resource_type_field_name=None), **ERRORS,
                   409: OpenApiResponse(PossibleDuplicateSerializer, description="`possible_duplicate`: this space already "
                                        "has a walk-in with this phone number. Only this space's names are listed.")},
    )
    def post(self, request, makerspace_id):
        makerspace = _makerspace_for_action(
            request.user, rbac.Action.ISSUE_DIRECT_LOAN, makerspace_id
        )
        _require(request.user, rbac.Action.ISSUE_DIRECT_LOAN, makerspace.id)
        serializer = WalkInMemberCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            membership = create_walk_in_member(
                request.user,
                makerspace,
                display_name=data["display_name"],
                email=data.get("email", ""),
                phone=data.get("phone", ""),
                application_answers=data.get("application_answers"),
                existing_user_id=data.get("existing_user_id"),
                another_person=data["another_person"],
            )
        except PossibleDuplicate as known:
            return Response({"code": "possible_duplicate", "candidates": known.candidates, "detail": gettext(
                "Someone with this phone number is already recorded here.")}, status=status.HTTP_409_CONFLICT)
        from apps.makerspaces.models import GuestPass
        if isinstance(membership, GuestPass):
            return Response(WalkInGuestPassOutcomeSerializer(membership).data, status=status.HTTP_201_CREATED)
        if isinstance(membership, MembershipRequest):
            return Response({"user_id": membership.user_id, "display_name": membership.user.display_name,
                             "username": membership.user.username,
                             "admission_request": AdmissionRequestSerializer(membership).data}, status=status.HTTP_201_CREATED)
        return Response(
            DirectLoanMemberSerializer(membership).data,
            status=status.HTTP_201_CREATED,
        )
