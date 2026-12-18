"""Decision 975 member route of the request-first join: read the form owed after acceptance, and complete it.

`member/makerspaces/<id>/admission/form` (`member-admission-form`). Own request only (another person's is 404).
GET works in every state so the screen can show a finished form read-only; PUT is accepted only while the
request is `accepted_awaiting_form` and before `form_due_at`. The answers are validated against the schema
snapshot taken when the request was made, so a form edited meanwhile never changes what this person is asked.
"""
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.core.input_bounds import MaxItemsValidator
from apps.makerspaces import membership_join_order as join_order
from apps.makerspaces.models import MembershipRequest
from apps.makerspaces.serializers_admission import AdmissionRequestSerializer
from apps.makerspaces.views_admission import ERRORS, own_admission_space


class AdmissionFormSerializer(serializers.Serializer):
    request_id = serializers.IntegerField()
    state = serializers.CharField()
    schema = serializers.JSONField(allow_null=True, help_text="The application form, staff-only questions removed.")
    answers = serializers.JSONField(allow_null=True, help_text="Saved answers snapshot, or null.")
    form_due_at = serializers.DateTimeField(allow_null=True)
    form_completed_at = serializers.DateTimeField(allow_null=True)
    editable = serializers.BooleanField(help_text="True only while the form is owed (accepted_awaiting_form).")


class AdmissionFormInputSerializer(serializers.Serializer):
    application_answers = serializers.JSONField(required=False, allow_null=True, validators=[MaxItemsValidator(200)])


def _own_request(user, makerspace_id):
    space = own_admission_space(user, makerspace_id)
    return get_object_or_404(MembershipRequest.objects.select_related("selected_plan", "makerspace"),
                             pk=_latest_id(space, user), makerspace=space, user=user)


def _latest_id(space, user):
    rows = MembershipRequest.objects.filter(makerspace=space, user=user, admission_managed=True)
    open_row = rows.filter(state__in=("accepted_awaiting_form", "requested", "awaiting_vouches", "awaiting_payment",
                                      "changes_requested", "held")).order_by("-created_at", "-pk").first()
    row = open_row or rows.order_by("-created_at", "-pk").first()
    return row.pk if row else 0


class MemberAdmissionFormView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "membership_request"

    def get_throttles(self):
        if self.request.method in {"GET", "HEAD"}:
            self.throttle_scope = "membership_admission_reads"
        return super().get_throttles()

    @extend_schema(tags=["Memberships"], summary="The join form owed after acceptance (request-first)",
                   responses={200: AdmissionFormSerializer, **ERRORS})
    def get(self, request, makerspace_id):
        row = _own_request(request.user, makerspace_id)
        return Response(AdmissionFormSerializer(join_order.form_payload(row)).data)

    @extend_schema(tags=["Memberships"], summary="Complete the join form after acceptance (request-first)",
                   description="Only the applicant, only while the request is `accepted_awaiting_form` and before "
                               "`form_due_at`. Validates against the form the request was made with and returns the "
                               "request to staff review (or activates it when an automatic decision applies). "
                               "Audited as membership.form_completed.",
                   request=AdmissionFormInputSerializer, responses={200: AdmissionRequestSerializer, **ERRORS})
    def put(self, request, makerspace_id):
        row = _own_request(request.user, makerspace_id)
        data = AdmissionFormInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        result = join_order.complete_form(request.user, row, data.validated_data.get("application_answers"))
        if not isinstance(result, MembershipRequest):  # an automatic decision activated the membership
            result = MembershipRequest.objects.get(pk=row.pk)
        return Response(AdmissionRequestSerializer(result).data)
