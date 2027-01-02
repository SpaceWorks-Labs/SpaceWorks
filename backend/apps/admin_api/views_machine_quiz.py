from django.http import Http404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.admin_api.machine_access import refuse_if_retired, resolve_machine
from apps.admin_api.permissions import IsActiveStaff
from apps.audit.services import record
from apps.forms_quiz.models import Quiz
from apps.machines.access import is_machine_admin
from apps.machines.models import Machine
from apps.machines.unit_access import require_member_access_authority
from apps.makerspaces.guards import require_module, require_module_locked
from apps.makerspaces.membership_features import membership_feature_on, require_membership_feature
from apps.openapi_errors import errors
from apps.tenant_migration.gate_runtime import tenant_write
from apps.constants import PRIVATE_NO_STORE, PRIVATE_NO_STORE_HEADERS


class MachineQuizInputSerializer(serializers.Serializer):
    quiz_id = serializers.IntegerField(allow_null=True, min_value=1, max_value=9223372036854775807)


class MachineQuizOptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Quiz
        fields = ("id", "title")


class MachineQuizSettingSerializer(serializers.Serializer):
    required_quiz = MachineQuizOptionSerializer(allow_null=True)
    quizzes_enabled = serializers.BooleanField()


class MachineQuizChoicesSerializer(MachineQuizSettingSerializer):
    count = serializers.IntegerField()
    next = serializers.CharField(allow_null=True)
    previous = serializers.CharField(allow_null=True)
    results = MachineQuizOptionSerializer(many=True)


class MachineQuizSearchSerializer(serializers.Serializer):
    search = serializers.CharField(required=False, allow_blank=True, max_length=200)


def _machine(actor, pk):
    machine = resolve_machine(actor, pk)
    require_module(machine.makerspace, "machines")
    if not is_machine_admin(actor, machine):
        raise PermissionDenied()
    return machine


def _setting(machine, enabled):
    current = Quiz.objects.filter(pk=machine.required_quiz_id, makerspace_id=machine.makerspace_id).first()
    return MachineQuizSettingSerializer({"required_quiz": current, "quizzes_enabled": enabled}).data


class MachineQuizView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Admin machines"], summary="Read the prerequisite and find eligible tests",
                   parameters=[MachineQuizSearchSerializer, OpenApiParameter("page", int)],
                   responses={200: MachineQuizChoicesSerializer, **errors(400, 401, 403, 404)})
    def get(self, request, pk):
        machine = _machine(request.user, pk)
        filters = MachineQuizSearchSerializer(data=request.query_params)
        filters.is_valid(raise_exception=True)
        enabled = membership_feature_on(machine.makerspace, "quizzes")
        rows = Quiz.objects.none()
        if enabled:
            rows = Quiz.objects.filter(makerspace_id=machine.makerspace_id, archived_at__isnull=True,
                                       title__icontains=filters.validated_data.get("search", ""))
        paginator = PageNumberPagination()
        paginator.page_size = 24
        page = paginator.paginate_queryset(rows, request, view=self)
        response = paginator.get_paginated_response(MachineQuizOptionSerializer(page, many=True).data)
        response.data.update(_setting(machine, enabled))
        response["Cache-Control"] = PRIVATE_NO_STORE
        return response

    @extend_schema(tags=["Admin machines"], summary="Set or clear the required test",
                   request=MachineQuizInputSerializer,
                   responses={200: MachineQuizSettingSerializer, **errors(400, 401, 403, 404, 409, 423)})
    def patch(self, request, pk):
        machine = _machine(request.user, pk)
        require_member_access_authority(request.user, machine)  # decision 2343
        serializer = MachineQuizInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        quiz_id = serializer.validated_data["quiz_id"]
        with tenant_write(machine.makerspace_id):
            space = require_module_locked(machine.makerspace_id, "machines")
            _machine(request.user, pk)
            # The same makerspace row lock orders this write with quiz archive and switch changes.
            if quiz_id is not None:
                require_membership_feature(space, "quizzes")
                if not Quiz.objects.filter(pk=quiz_id, makerspace=space, archived_at__isnull=True).exists():
                    raise Http404
            locked = Machine.objects.select_for_update().get(pk=pk, makerspace=space)
            require_member_access_authority(request.user, locked)
            refuse_if_retired(locked)
            before = locked.required_quiz_id
            if before != quiz_id:
                locked.required_quiz_id = quiz_id
                locked.save(update_fields=["required_quiz", "updated_at"])
                record(request.user, "machine.required_quiz_changed", makerspace=space, target=locked,
                       meta={"from_quiz_id": before, "to_quiz_id": quiz_id})
            payload = _setting(locked, membership_feature_on(space, "quizzes"))
        return Response(payload, headers=PRIVATE_NO_STORE_HEADERS)
