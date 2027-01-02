"""Work-order routes (machines D7, MT3): list, create, edit, move and assign.

Rows are scoped by subject: machine work orders through the actor's machine scope,
item ones through `edit_inventory`, room ones through `manage_bookings`; each subject
kind only while its parent's maintenance switch is on (#128 C-9).
"""

from django.utils.translation import gettext
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from apps.payments.money_fields import MoneyField
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, deny_local
from apps.core.ascii_int import ascii_int
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.makerspaces.models import Makerspace
from apps.makerspaces.platform import feature_enabled
from apps.maintenance.serializers_cost import MaintenanceCostFields

from . import work_orders as service
from .work_order_filters import QUEUE_PARAMETERS, narrow_orders, status_counts
from .models import WorkOrder
from apps.makerspaces.constants import MACHINES_MAINTENANCE

ERRORS = {code: ErrorSerializer for code in (400, 401, 403, 404)}


class WorkOrderSerializer(serializers.ModelSerializer):
    subject_id = serializers.SerializerMethodField()
    subject_label = serializers.SerializerMethodField()
    assignee_id = serializers.IntegerField(read_only=True, allow_null=True)
    my_moves = serializers.SerializerMethodField(
        help_text="With `assignee=me`: the statuses the caller may move this order to. Otherwise null.")
    space_currency = serializers.SerializerMethodField(help_text="The currency a cost entered on closing is in.")

    class Meta:
        model = WorkOrder
        fields = ["id", "subject_type", "subject_id", "subject_label", "title", "description", "priority", "status",
                  "takes_machine_down", "due_on", "assignee_id", "resolution", "schedule_id", "log_id",
                  "created_at", "updated_at", "started_at", "closed_at", "my_moves",
                  "space_currency"]
        read_only_fields = fields

    def get_my_moves(self, row) -> list[str] | None:
        moves = self.context.get("moves")
        return moves(row) if moves else None

    def get_space_currency(self, row) -> str:
        known = self.context.setdefault("currencies", {})  # one read per space, not one per row
        if row.makerspace_id not in known:
            from .ledger import clean_currency
            known[row.makerspace_id] = clean_currency(row.makerspace, None)
        return known[row.makerspace_id]

    def get_subject_id(self, row) -> int:
        return row.machine_id or row.product_id or row.asset_id or row.space_id

    def get_subject_label(self, row) -> str:
        subject = row.subject
        return getattr(subject, "name", "") or getattr(subject, "asset_tag", "") or str(subject)


class WorkOrderPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = WorkOrderSerializer(many=True)
    status_counts = serializers.DictField(child=serializers.IntegerField(),
                                          help_text="Rows per status under every filter but `status` (UX-PRO-FIX-2).")


class WorkOrderCreateSerializer(serializers.Serializer):
    subject_type = serializers.ChoiceField(choices=WorkOrder.Subject.choices)
    subject_id = serializers.IntegerField(min_value=1)
    title = serializers.CharField(max_length=200)
    description = serializers.CharField(required=False, allow_blank=True, default="", max_length=10000)
    priority = serializers.ChoiceField(choices=WorkOrder.Priority.choices, default="normal")
    due_on = serializers.DateField(required=False, allow_null=True, default=None)
    takes_machine_down = serializers.BooleanField(default=False)


class WorkOrderMoveSerializer(MaintenanceCostFields):
    status = serializers.ChoiceField(choices=[S for S in WorkOrder.Status.values if S != "open"])
    resolution = serializers.CharField(required=False, allow_blank=True, default="", max_length=2000)
    cost = MoneyField(required=False, allow_null=True, max_digits=13, decimal_places=3, min_value=0,
                                    default=None)
    parts_note = serializers.CharField(required=False, allow_blank=True, default="", max_length=2000)


class WorkOrderAssignSerializer(serializers.Serializer):
    assignee_id = serializers.IntegerField(allow_null=True, min_value=1)


def _subject(space, subject_type, pk):
    from apps.bookings.models import BookableSpace
    from apps.inventory.models import InventoryAsset, InventoryProduct
    from apps.machines.models import Machine
    model = {"machine": Machine, "inventory_product": InventoryProduct, "inventory_asset": InventoryAsset,
             "bookable_space": BookableSpace}[subject_type]
    return get_object_or_404(model.objects.filter(makerspace=space), pk=pk)


def visible(actor, space, *, include_disabled_assignments=False):
    from apps.machines.access import scope_machines_for_actor
    from apps.machines.models import Machine
    rows, allowed = WorkOrder.objects.filter(makerspace=space), Q(pk__in=[])
    if feature_enabled(space, MACHINES_MAINTENANCE):
        machines = scope_machines_for_actor(actor, Machine.objects.filter(makerspace=space)).values("pk")
        allowed |= Q(subject_type="machine", machine_id__in=machines)
    if feature_enabled(space, "inventory.maintenance") and rbac.can(actor, rbac.Action.EDIT_INVENTORY, space.pk):
        allowed |= Q(subject_type__in=("inventory_product", "inventory_asset"))
    if feature_enabled(space, "bookings.room_maintenance") and rbac.can(actor, rbac.Action.MANAGE_BOOKINGS, space.pk):
        allowed |= Q(subject_type="bookable_space")
    from .work_order_technician import technician_q
    allowed |= technician_q(actor, space)  # decision 242(n): assigned and covered work orders
    if not include_disabled_assignments:
        rows = rows.filter(subject_type__in=[kind for kind, key in _SUBJECT_FEATURE.items() if feature_enabled(space, key)])
    return service.scope_enabled_repairs(rows.filter(allowed).distinct(), space)


def _space(actor, makerspace_id):
    return get_object_or_404(rbac.scope_by_makerspace(actor, Makerspace.objects.all(), makerspace_field="pk"),
                             pk=makerspace_id)


#: The area switch `visible()` reads for each subject type; off means the surface answers 404 to everyone (448).
_SUBJECT_FEATURE = {
    "machine": "machines.maintenance",
    "inventory_product": "inventory.maintenance",
    "inventory_asset": "inventory.maintenance",
    "bookable_space": "bookings.room_maintenance",
}


def _order(actor, pk):
    row = WorkOrder.objects.select_related("makerspace").filter(pk=pk).first()
    if row is None:
        raise Http404
    in_scope = rbac.scope_by_makerspace(actor, WorkOrder.objects.filter(pk=pk)).exists()
    # An assignee may receive the typed capability refusal from the mutation service.
    found = visible(actor, row.makerspace, include_disabled_assignments=True).filter(pk=row.pk).first() if in_scope else None
    if found is None:
        # 593: staff standing without reach is 403, no standing is 404. A repair whose area switch is off stays
        # a plain 404 for everyone (448).
        def switched_off(_space_id):
            feature = _SUBJECT_FEATURE.get(row.subject_type)
            if feature is not None and not feature_enabled(row.makerspace, feature):
                raise Http404
            if not service.scope_enabled_repairs(WorkOrder.objects.filter(pk=row.pk), row.makerspace).exists():
                raise Http404
            # Decision 1069: a role holding a maintenance base action but out of reach of this order is a 404.
            from .repairs.views_common import REPAIR_BASE_ACTIONS
            if any(rbac.can(actor, action, row.makerspace_id) for action in REPAIR_BASE_ACTIONS):
                raise Http404
        deny_local(actor, row.makerspace_id, before=switched_off)
    return found


class WorkOrderListView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Admin maintenance"], summary="Work orders in my scope",
                   parameters=[OpenApiParameter("status", str, required=False),
                               OpenApiParameter("machine", int, required=False),
                               OpenApiParameter("page", int, required=False), *QUEUE_PARAMETERS],
                   responses={200: WorkOrderPageSerializer, **ERRORS})
    def get(self, request, makerspace_id):
        space = _space(request.user, makerspace_id)
        rows = narrow_orders(visible(request.user, space), request.query_params, request.user, space)
        if machine_id := ascii_int(request.query_params.get("machine")):
            rows = rows.filter(machine_id=machine_id)
        counts = status_counts(rows)
        if status_value := request.query_params.get("status"):
            rows = rows.filter(status__in=status_value.split(","))
        paginator = PageNumberPagination()
        paginator.page_size = 24
        page = paginator.paginate_queryset(rows.select_related("makerspace", "machine", "product", "asset", "space"),
                                           request, view=self)
        mine = request.query_params.get("assignee") == "me"
        context = {"moves": service.moves_for(request.user, space)} if mine else {}
        response = paginator.get_paginated_response(WorkOrderSerializer(page, many=True, context=context).data)
        response.data["status_counts"] = counts
        return response

    @extend_schema(tags=["Admin maintenance"], summary="Open a work order",
                   request=WorkOrderCreateSerializer, responses={201: WorkOrderSerializer, **ERRORS})
    def post(self, request, makerspace_id):
        space = _space(request.user, makerspace_id)
        payload = WorkOrderCreateSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = dict(payload.validated_data)
        subject = _subject(space, data["subject_type"], data.pop("subject_id"))
        order = service.create_work_order(request.user, space, subject=subject, **data)
        return Response(WorkOrderSerializer(order).data, status=status.HTTP_201_CREATED)


class WorkOrderMoveView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Admin maintenance"], summary="Start, hold, close or cancel a work order",
                   request=WorkOrderMoveSerializer, responses={200: WorkOrderSerializer, **ERRORS})
    def post(self, request, pk):
        order = _order(request.user, pk)
        payload = WorkOrderMoveSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data
        order = service.move(request.user, order, data["status"], resolution=data["resolution"],
                             log_cost=data["cost"], parts_note=data["parts_note"],
                             log_cost_method=data["cost_method"], log_cost_currency=data["cost_currency"])
        return Response(WorkOrderSerializer(order).data)


def _may_choose(actor, order, person_id):
    """Limited staff assign the people of their unit (963, 2240); whoever has the order already may keep it."""
    from apps.makerspaces.staff_limits import visible_user_ids

    from .repairs import areas
    action = areas.MANAGER_ACTION[areas.SUBJECT_AREA[order.subject_type]]
    reach = visible_user_ids(actor, order.makerspace_id, action)
    return reach is None or person_id == order.assignee_id or person_id in reach


class WorkOrderAssignView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Admin maintenance"], summary="Assign a work order to a staff member (or clear it)",
                   request=WorkOrderAssignSerializer, responses={200: WorkOrderSerializer, **ERRORS})
    def post(self, request, pk):
        from apps.accounts.models import User
        order = _order(request.user, pk)
        payload = WorkOrderAssignSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        assignee_id = payload.validated_data["assignee_id"]
        assignee = User.objects.filter(pk=assignee_id).first() if assignee_id else None
        if assignee_id and (assignee is None or not _may_choose(request.user, order, assignee_id)):
            raise serializers.ValidationError({"assignee_id": gettext("Assign a staff member of this makerspace.")})
        return Response(WorkOrderSerializer(service.assign(request.user, order, assignee)).data)
