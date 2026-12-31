"""Lockout/tag-out routes for staff (safety.tagout). Off = 404; operate to tag out and read, manage to release."""
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.admin_api.machine_access import refuse_if_retired, resolve_machine
from apps.accounts.rbac import Action
from apps.admin_api.permissions import IsActiveStaff
from apps.makerspaces.colleague_names import staff_name
from apps.makerspaces.folded_capabilities import require_capability
from apps.openapi_errors import errors
from apps.separability.registry import runtime_active

from . import access, tagout
from .models import MachineDowntime

ERRORS = errors(400, 401, 403, 404, 409)


def _name(user):
    return (user.display_name or user.get_full_name().strip() or user.username) if user else None


class TagOutRowSerializer(serializers.ModelSerializer):
    started_by_name = serializers.SerializerMethodField()
    ended_by_name = serializers.SerializerMethodField()

    class Meta:
        model = MachineDowntime
        fields = ["id", "reason", "started_at", "ended_at", "started_by_name", "ended_by_name"]

    def _staff(self, row, user):
        return staff_name(self.context, row.machine.makerspace_id, (Action.MANAGE_MACHINES,), user, _name(user)) or None

    def get_started_by_name(self, row) -> str | None:
        return self._staff(row, row.started_by)

    def get_ended_by_name(self, row) -> str | None:
        return self._staff(row, row.ended_by)


class TagOutStateSerializer(serializers.Serializer):
    tagged_out = serializers.BooleanField()
    # Answered by tagging out only: what the machine's adapters were told.
    stop_queued = serializers.BooleanField(required=False, help_text="Everything that needs a stop has one on its way.")
    may_still_run = serializers.BooleanField(
        required=False, help_text="Something had already reached the machine: check it. False never means it is off.")
    unreachable = serializers.BooleanField(
        required=False, help_text="An adapter that would need a stop is revoked or switched off.")
    session_not_closed = serializers.BooleanField(
        required=False, help_text="The machine is tagged out, but a session on it could not be closed.")
    offline_access_until = serializers.DateTimeField(
        required=False, allow_null=True,
        help_text="A list already on an adapter may let people in without a connection until then.")
    current = TagOutRowSerializer(allow_null=True)
    history = TagOutRowSerializer(many=True)
    can_tag_out = serializers.BooleanField()
    can_release = serializers.BooleanField()


class TagOutRequestSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=300, trim_whitespace=True)


class TagOutReleaseSerializer(serializers.Serializer):
    note = serializers.CharField(max_length=300, trim_whitespace=True)


def _state(machine, user):
    current = tagout.open_tagout(machine)
    history = MachineDowntime.objects.select_related("machine", "started_by", "ended_by").filter(
        machine=machine, kind=tagout.KIND)[:50]
    return TagOutStateSerializer({
        "tagged_out": current is not None, "current": current, "history": list(history),
        "offline_access_until": _offline_access_until(machine) if current is not None else None,
        "can_tag_out": machine.is_active and access.can_operate_machine(user, machine),
        "can_release": access.can_manage_machine(user, machine)}, context={"actor": user}).data


def _offline_access_until(machine):
    if not runtime_active("devices"):
        return None
    from apps.devices.tagout_hold import offline_access_until
    return offline_access_until(machine.pk, timezone.now())


def _machine(request, pk, *, operate=True):
    machine = resolve_machine(request.user, pk)
    machine.makerspace = require_capability(machine.makerspace_id, tagout.FEATURE)
    check = access.can_operate_machine if operate else access.can_manage_machine
    if not check(request.user, machine):
        raise PermissionDenied()
    return machine


class MachineTagOutView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Admin machines"], summary="A machine's tag-out state and history",
                   responses={200: TagOutStateSerializer, **ERRORS})
    def get(self, request, pk):
        return Response(_state(_machine(request, pk), request.user))

    @extend_schema(tags=["Admin machines"], summary="Tag a machine out for safety",
                   request=TagOutRequestSerializer, responses={201: TagOutStateSerializer, **ERRORS})
    def post(self, request, pk):
        machine = _machine(request, pk)
        refuse_if_retired(machine)  # 1136(a), 1190
        payload = TagOutRequestSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        row = tagout.tag_out(machine, request.user, payload.validated_data["reason"])
        return Response({**_state(machine, request.user), **(row.adapter_hold or {})}, status=201)


class MachineTagOutReleaseView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Admin machines"], summary="Sign off and release a tag-out",
                   request=TagOutReleaseSerializer, responses={200: TagOutStateSerializer, **ERRORS})
    def post(self, request, pk):
        machine = _machine(request, pk, operate=False)
        payload = TagOutReleaseSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        tagout.release(machine, request.user, payload.validated_data["note"])
        return Response(_state(machine, request.user))
