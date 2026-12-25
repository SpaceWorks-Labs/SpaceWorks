"""'My machine access' (decision 319): the member's own grants and the machines open to every member.

Own rows only (never other members, never the staff note), in the member's own space, behind the
`machines` module. Replaces the retired own-certifications list.
"""
from django.db.models import Q
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.makerspaces.guards import require_module
from apps.makerspaces.member_activity_service import active_membership
from apps.makerspaces.membership_features import membership_feature_on
from apps.openapi_errors import errors

from .models import Machine, MachineAccessGrant
from .access_grants import passing_quiz_ids


class MemberAccessGrantSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    machine_id = serializers.IntegerField(allow_null=True)
    machine_name = serializers.CharField(allow_null=True)
    machine_type_name = serializers.CharField(allow_null=True)
    granted_at = serializers.DateTimeField()
    expires_at = serializers.DateTimeField(allow_null=True)
    status = serializers.ChoiceField(choices=["live", "expired"])


class OpenMachineSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()


class TaggedOutMachineSerializer(serializers.Serializer):
    machine_id = serializers.IntegerField()
    since = serializers.DateTimeField()


class RequiredMachineTestSerializer(serializers.Serializer):
    machine_id = serializers.IntegerField()
    machine_name = serializers.CharField()
    quiz_title = serializers.CharField(allow_null=True)
    quiz_id = serializers.IntegerField(allow_null=True, help_text="The test to open; null while it cannot be taken.")
    passed = serializers.BooleanField()


class MemberMachineAccessSerializer(serializers.Serializer):
    grants = MemberAccessGrantSerializer(many=True)
    open_machines = OpenMachineSerializer(many=True)
    tagged_out_machines = TaggedOutMachineSerializer(
        many=True, help_text="Machines among the above held out for safety (safety.tagout); empty while the capability is off.")
    required_tests = RequiredMachineTestSerializer(many=True)


class MemberMachineAccessView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=["Member machines"], summary="Your machine access", request=None,
                   responses={200: MemberMachineAccessSerializer, **errors(401, 403, 404)})
    def get(self, request, makerspace_id):
        membership = active_membership(request.user, makerspace_id)
        if membership is None:
            raise PermissionDenied()
        require_module(membership.makerspace, "machines")
        now = timezone.now()
        rows = MachineAccessGrant.objects.filter(
            makerspace=membership.makerspace, member=request.user, revoked_at__isnull=True,
        ).select_related("machine", "machine_type").order_by("-granted_at", "-pk")
        grants = [{"id": row.pk, "machine_id": row.machine_id, "machine_name": row.machine.name if row.machine_id else None,
                   "machine_type_name": row.machine_type.name if row.machine_type_id else None,
                   "granted_at": row.granted_at, "expires_at": row.expires_at,
                   "status": "live" if row.is_live(now) else "expired"} for row in rows]
        open_machines = Machine.objects.filter(makerspace=membership.makerspace, is_active=True, is_public=True,
                                               open_to_all_members=True).order_by("name", "pk")
        from .tagout import open_map
        ids = {row["machine_id"] for row in grants if row["machine_id"]} | {m.pk for m in open_machines}
        held = open_map(membership.makerspace, sorted(ids))
        type_ids = {row.machine_type_id for row in rows if not row.machine_id and row.is_live(now)}
        required = _required_tests(request.user, membership.makerspace, ids, type_ids)
        return Response({"grants": grants, "open_machines": [{"id": m.pk, "name": m.name} for m in open_machines],
                         "tagged_out_machines": [{"machine_id": mid, "since": since} for mid, since in sorted(held.items())],
                         "required_tests": required})


def _required_tests(user, space, ids, type_ids):
    rows = list(Machine.objects.filter(
        Q(pk__in=ids) | Q(machine_type_id__in=type_ids, is_public=True),
        makerspace=space, is_active=True, required_quiz__makerspace=space,
    ).select_related("required_quiz").order_by("name", "pk"))
    if not rows:
        return []
    enabled = membership_feature_on(space, "quizzes")
    quizzes = {machine.required_quiz_id for machine in rows}
    passed = set(passing_quiz_ids(user, space).filter(quiz_id__in=quizzes).values_list(
        "quiz_id", flat=True,
    ).distinct()) if enabled else set()
    return [{"machine_id": machine.pk, "machine_name": machine.name,
             "quiz_title": machine.required_quiz.title if enabled and not machine.required_quiz.archived_at else None,
             # What the member can open: nothing while tests are off or this one is archived.
             "quiz_id": machine.required_quiz_id if enabled and not machine.required_quiz.archived_at else None,
             "passed": machine.required_quiz_id in passed} for machine in rows]
