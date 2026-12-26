"""Staff machine access (decision 319): who may use which machine, granted by the Space Manager.

`GET/POST makerspaces/<id>/machine-access` lists and grants (one or many members, one machine or one machine
type, optional expiry and note); `POST machine-access/<pk>/revoke` revokes; `PATCH machines/<pk>/open-access`
turns "open to all members" on or off. Authority is the machine authority itself (`access_grants_services`):
the Space Manager always, a Machine Manager inside their machine scope. A row outside the caller's space or
scope is a 404 / absent, never a 403 that confirms it exists.
"""
from django.utils.translation import gettext
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from apps.core.lock_order import lock_makerspaces
from apps.core.ascii_int import ascii_int
from apps.accounts.bare_lookup import get_object_or_404, get_or_bare_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.machine_access import refuse_if_retired, resolve_machine
from apps.admin_api.permissions import IsActiveStaff
from apps.audit import services as audit
from apps.machines import access
from apps.machines.access_grants_services import bulk_grant, can_grant, revoke_access
from apps.machines.models import Machine, MachineAccessGrant, MachineType
from apps.machines.unit_access import require_member_access_authority
from apps.makerspaces.guards import require_module
from apps.makerspaces.member_unit_scope import narrow_memberships, narrow_user_queryset, require_user_in_scope
from apps.makerspaces.models import Makerspace, MakerspaceMembership
from apps.openapi_errors import errors


NOT_A_MEMBER = "An active member of this makerspace is required."


from apps.admin_api.serializers_machine_access import (  # noqa: F401 -- re-exported for existing importers
    MachineAccessCreateResultSerializer,
    MachineAccessCreateSerializer,
    MachineAccessGrantFailureSerializer,
    MachineAccessGrantPageSerializer,
    MachineAccessGrantSerializer,
    MachineAccessRevokeSerializer,
    OpenAccessSerializer,
    _name,
    grant_status,
)


def _space(user, makerspace_id):
    space = get_object_or_404(rbac.scope_by_makerspace(user, Makerspace.objects.all(), makerspace_field="id"),
                              pk=makerspace_id)
    require_module(space, "machines")
    if not rbac.can(user, rbac.Action.MANAGE_MACHINES, space.pk):
        raise PermissionDenied()
    return space


def _allowed(user, space, rows, *, machine=None):
    """`(rows, revocable)`: the grants the caller may see, and `(machine_ids, type_ids)` they may also revoke.

    persona-fx-machines F15: on one machine's Access tab (`machine`), a type-wide grant of its type is
    READ for anyone who may grant on that machine -- it clears that machine too -- but only someone who
    may grant on the type revokes it (`can_grant`, unchanged)."""
    machines = Machine.objects.filter(makerspace=space, pk__in=rows.order_by().values("machine_id"))
    types = MachineType.objects.filter(pk__in=rows.order_by().values("machine_type_id"))
    machine_ids = [row.pk for row in machines.select_related("machine_type") if can_grant(user, space, machine=row)]
    type_ids = [row.pk for row in types if can_grant(user, space, machine_type=row)]
    visible = Q(machine_id__in=machine_ids) | Q(machine_type_id__in=type_ids)
    if machine is not None and can_grant(user, space, machine=machine):
        visible |= Q(machine__isnull=True, machine_type_id=machine.machine_type_id)
    return rows.filter(visible), (set(machine_ids), set(type_ids))


def _narrow(space, rows, key, value):
    """`machine_id` also lists that machine's type-wide grants; `machine_type_id` also lists its machines'."""
    if key == "machine_id":
        machine = Machine.objects.select_related("machine_type").filter(makerspace=space, pk=value).first()
        type_id = machine.machine_type_id if machine else None
        return rows.filter(Q(machine_id=value) | Q(machine__isnull=True, machine_type_id=type_id)), machine
    if key == "machine_type_id":
        return rows.filter(Q(machine_type_id=value) | Q(machine__machine_type_id=value)), None
    return rows.filter(**{key: value}), None


class MachineAccessView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Admin machines"], summary="List machine access grants",
                   parameters=[OpenApiParameter("page", int, OpenApiParameter.QUERY),
                               OpenApiParameter("machine_id", int, OpenApiParameter.QUERY),
                               OpenApiParameter("machine_type_id", int, OpenApiParameter.QUERY),
                               OpenApiParameter("member_id", int, OpenApiParameter.QUERY),
                               OpenApiParameter("source", str, OpenApiParameter.QUERY,
                                                enum=list(MachineAccessGrant.Source.values)),
                               OpenApiParameter("status", str, OpenApiParameter.QUERY,
                                                enum=["live", "expired", "revoked", "all"])],
                   responses={200: MachineAccessGrantPageSerializer, **errors(400, 401, 403, 404)})
    def get(self, request, makerspace_id):
        space = _space(request.user, makerspace_id)
        rows = MachineAccessGrant.objects.filter(makerspace=space).select_related(
            "member", "machine", "machine_type", "granted_by", "makerspace")
        machine = None
        for key in ("machine_id", "machine_type_id", "member_id"):
            raw = request.query_params.get(key)
            if raw:
                value = ascii_int(raw)
                if value is None:
                    raise serializers.ValidationError({key: gettext("Must be a number.")})
                rows, found = _narrow(space, rows, key, value)
                machine = found or machine
        source = request.query_params.get("source")
        if source:
            # `source=migration` is the "review converted grants" list (decision 335(a)).
            if source not in MachineAccessGrant.Source.values:
                raise serializers.ValidationError({"source": gettext("Unknown grant source.")})
            rows = rows.filter(source=source)
        now, wanted = timezone.now(), request.query_params.get("status", "live")
        if wanted == "revoked":
            rows = rows.filter(revoked_at__isnull=False)
        elif wanted == "live":
            rows = rows.filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now), revoked_at__isnull=True)
        elif wanted == "expired":
            rows = rows.filter(expires_at__lte=now, revoked_at__isnull=True)
        elif wanted != "all":
            raise serializers.ValidationError({"status": gettext("Unknown grant status.")})
        rows = narrow_user_queryset(rows, request.user, space.pk, "member_id", "manage_machines")  # decision 963
        rows, revocable = _allowed(request.user, space, rows, machine=machine)
        paginator = PageNumberPagination()
        paginator.page_size = 24
        page = paginator.paginate_queryset(rows, request, view=self)
        return paginator.get_paginated_response(
            MachineAccessGrantSerializer(page, many=True, context={"request": request, "revocable": revocable}).data)

    @extend_schema(tags=["Admin machines"], summary="Grant machine access to one or many members",
                   request=MachineAccessCreateSerializer,
                   responses={201: MachineAccessCreateResultSerializer,
                              **errors(400, 401, 403, 404, 409, e409="machine_retired: the machine is retired (1229).")})
    def post(self, request, makerspace_id):
        space = _space(request.user, makerspace_id)
        data = MachineAccessCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        machine = get_object_or_404(Machine, pk=v["machine_id"], makerspace=space) if v.get("machine_id") else None
        machine_type = None
        if v.get("machine_type_id"):
            # `makerspace__in=[space, None]` silently drops None, so built-in types were a 404 (M8).
            machine_type = get_object_or_404(MachineType.objects.filter(
                Q(makerspace=space) | Q(makerspace__isnull=True)), pk=v["machine_type_id"])
        if not can_grant(request.user, space, machine=machine, machine_type=machine_type):
            raise PermissionDenied()
        if machine is not None:
            refuse_if_retired(machine)  # 1136(a), 1190: a grant on a retired machine was a 201 (MACH-FINISH)
        wanted = set(v["member_ids"]) | set(MakerspaceMembership.objects.filter(
            makerspace=space, pk__in=v["membership_ids"]).values_list("user_id", flat=True))
        # Only this space's active members are ever looked up (L-M4): an account that exists elsewhere
        # and an id that exists nowhere get the same answer, so the route is no global user-id oracle.
        # Decision 963: a unit/grouping-limited machine manager reaches only members inside their scope; an
        # out-of-scope id gets the same "not a member" answer as an id that exists nowhere.
        memberships = narrow_memberships(MakerspaceMembership.objects.filter(
            makerspace=space, status="active", user__is_active=True, user_id__in=wanted,
        ), request.user, space.pk, "manage_machines").select_related("user")
        admitted = {membership.user_id: membership for membership in memberships}
        members = [membership.user for membership in admitted.values()]
        done, failed = bulk_grant(request.user, space, members, machine=machine, machine_type=machine_type,
                                  expires_at=v.get("expires_at"), note=v.get("note", ""))
        for failure in failed:
            failure["membership_id"] = admitted[failure["member_id"]].pk
        failed += [{"member_id": pk, "detail": gettext(NOT_A_MEMBER)} for pk in sorted(wanted - admitted.keys())]
        return Response({"granted": MachineAccessGrantSerializer(
            done, many=True, context={"request": request}).data, "failed": failed}, status=201)


class MachineAccessRevokeView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Admin machines"], summary="Revoke a machine access grant",
                   description="Decision 2137: `reason` is required (400 when blank) and audited. The member's live "
                               "sessions on machines this grant no longer admits stop now (staff reason, flagged for "
                               "review).",
                   request=MachineAccessRevokeSerializer,
                   responses={200: MachineAccessGrantSerializer, **errors(400, 401, 403, 404)})
    def post(self, request, pk):
        row = get_or_bare_404(rbac.scope_by_makerspace(request.user, MachineAccessGrant.objects.select_related(
            "machine", "machine_type", "makerspace", "member"), makerspace_field="makerspace_id"), pk=pk)
        require_module(row.makerspace, "machines")
        # A grant outside the caller's machine scope is as absent as one in another space (L-M4).
        if not can_grant(request.user, row.makerspace, machine=row.machine, machine_type=row.machine_type):
            raise Http404
        require_user_in_scope(request.user, row.makerspace_id, row.member_id, "manage_machines")  # decision 963
        body = MachineAccessRevokeSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        return Response(MachineAccessGrantSerializer(
            revoke_access(request.user, row, reason=body.validated_data["reason"]), context={"request": request}).data)


class MachineOpenAccessView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Admin machines"], summary="Open a machine to all members, or close it",
                   request=OpenAccessSerializer,
                   responses={200: OpenAccessSerializer,
                              **errors(400, 401, 403, 404, 409, e409="machine_retired: the machine is retired (1190).")})
    def patch(self, request, pk):
        machine = resolve_machine(request.user, pk)
        require_module(machine.makerspace_id, "machines")
        if not access.is_machine_admin(request.user, machine):
            raise PermissionDenied()
        require_member_access_authority(request.user, machine)  # decision 2343
        refuse_if_retired(machine)  # 1136(a), 1190
        data = OpenAccessSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        value = data.validated_data["open_to_all_members"]
        with transaction.atomic():
            lock_makerspaces((machine.makerspace_id,), role="write")
            locked = Machine.objects.select_for_update().get(pk=machine.pk)
            require_member_access_authority(request.user, locked)
            if locked.open_to_all_members != value:
                previous, locked.open_to_all_members = locked.open_to_all_members, value
                locked.save(update_fields=["open_to_all_members", "updated_at"])
                audit.record(request.user, "machine.open_access_changed", makerspace=locked.makerspace, target=locked,
                             meta={"from": previous, "to": value})
        return Response({"open_to_all_members": locked.open_to_all_members})
