"""POST admin/makerspace/<id>/requests/send-reminders (persona-fx-lending F9)."""
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.hardware_requests.loan_depth_views import _staff_space
from apps.hardware_requests.manual_reminder_outcome import REASONS
from apps.hardware_requests.manual_reminders import send_manual_reminders
from apps.hardware_requests.models import HardwareRequest


class SendRemindersSerializer(serializers.Serializer):
    request_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1, max_value=9223372036854775807), min_length=1, max_length=50,
    )


class SendRemindersResultSerializer(serializers.Serializer):
    sent = serializers.ListField(child=serializers.IntegerField())
    waiting = serializers.ListField(child=serializers.IntegerField())
    reasons = serializers.DictField(child=serializers.ChoiceField(choices=REASONS))
    not_sent = serializers.ListField(child=serializers.IntegerField())


def reminder_scope(request, makerspace_id):
    """The space and the actor's return-scoped loans; shared with the tenant write-authority preflight."""
    space = _staff_space(request, makerspace_id, rbac.Action.RETURN_REQUEST)
    rows = rbac.scope_by_action(request.user, rbac.Action.RETURN_REQUEST, HardwareRequest.objects.all())
    payload = SendRemindersSerializer(data=request.data)
    payload.is_valid(raise_exception=True)
    return space, rows, payload.validated_data["request_ids"]


class SendRemindersView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Loans"], summary="Send a return reminder now for one or more active loans",
        description=("Queues the borrower's return reminder through the same notification path as the scheduled "
                     "ladder. Every id must be an active loan in this space (else 404). Each id comes back in `sent`, "
                     "`waiting` (queued) or `not_sent` (nobody could be reached; `reasons` says why). A loan a staff "
                     "reminder reached, or is waiting to reach, in the last 24 hours refuses the whole call with 409 "
                     "`reminder_recent`. Needs return_request."),
        request=SendRemindersSerializer,
        responses={200: SendRemindersResultSerializer, **{code: ErrorSerializer for code in (400, 401, 403, 404, 409)}},
    )
    def post(self, request, makerspace_id):
        space, rows, ids = reminder_scope(request, makerspace_id)
        return Response(send_manual_reminders(request.user, space, rows, ids))
