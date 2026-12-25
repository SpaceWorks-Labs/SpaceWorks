from django.utils.translation import gettext
from django.db import transaction
from django.db.models import CharField, Exists, OuterRef
from django.db.models.functions import Cast
from django.utils.crypto import salted_hmac
from django.http import Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, deny_local
from apps.audit import services as audit
from apps.audit.command_retry import REPEAT_PARAMETER, mark_repeat, repeated
from apps.core.lock_order import lock_makerspace_rows, lock_makerspaces
from apps.makerspaces.guards import require_feature
from apps.makerspaces.models import Makerspace
from apps.procurement.serializers import ToBuyItemSerializer
from apps.procurement import access
from apps.procurement.models import ToBuyItem
from apps.procurement.restock_declines import decline, is_open
from apps.procurement.services_bought import (
    OPEN, cost_currencies, purchase_entries, purchase_recorded, stamp_progress,
)
from apps.procurement.views_common import (
    KIND_PARAM,
    PROCUREMENT_ERROR_RESPONSES,
    STATUS_PARAM,
    apply_status_filter,
    list_limit,
    receipt_queryset_related,
    require_item_switch,
    require_tobuy,
)
from apps.makerspaces.folded_capabilities import (
    require_capability, require_capability_locked, tobuy_key, tobuy_kinds_on,
)


def _procurement_scope(actor):
    return rbac.makerspaces_for_actions(
        actor, rbac.Action.EDIT_INVENTORY, rbac.Action.MANAGE_PRINTING,
        rbac.Action.MANAGE_MAKERSPACE,
    )


def _scoped_items(actor):
    scope = _procurement_scope(actor)
    ledger = purchase_entries().filter(makerspace_id=OuterRef("makerspace_id"), source_id=Cast(OuterRef("pk"), CharField()))
    rows = ToBuyItem.objects.annotate(_purchase_recorded=Exists(ledger))
    return rows if scope is rbac.ALL else rows.filter(makerspace_id__in=scope)


def _scoped_makerspace(actor, pk):
    # Identity visibility preserves the existing empty-list/403 contract for
    # local handover staff. Organization-derived procurement authority also counts.
    scope = rbac.resolve_scope(actor)
    actions = _procurement_scope(actor)
    if scope is not rbac.ALL:
        scope = rbac.ALL if actions is rbac.ALL else scope | actions
    rows = Makerspace.objects.all()
    return get_object_or_404(rows if scope is rbac.ALL else rows.filter(pk__in=scope), pk=pk)


@extend_schema(tags=["Procurement"])
class ToBuyListCreateView(generics.ListCreateAPIView):
    serializer_class = ToBuyItemSerializer
    permission_classes = [IsActiveStaff]
    pagination_class = None

    def get_queryset(self):
        makerspace_id = self.kwargs["makerspace_id"]
        scope = _procurement_scope(self.request.user)
        if scope is not rbac.ALL and makerspace_id not in scope:
            deny_local(self.request.user, makerspace_id, before=require_tobuy)
        require_tobuy(_scoped_makerspace(self.request.user, makerspace_id))
        limit = list_limit(self.request)
        queryset = access.scope_items(_scoped_items(self.request.user), self.request.user, makerspace_id)
        queryset = apply_status_filter(queryset, self.request)
        return receipt_queryset_related(queryset).order_by("-created_at", "-id")[:limit]

    @extend_schema(
        summary="List to-buy items for a makerspace",
        parameters=[OpenApiParameter("limit", OpenApiTypes.INT, OpenApiParameter.QUERY), STATUS_PARAM],
        responses={200: ToBuyItemSerializer(many=True), **PROCUREMENT_ERROR_RESPONSES},
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(summary="Add a to-buy item", responses={201: ToBuyItemSerializer, **PROCUREMENT_ERROR_RESPONSES},
                   parameters=[KIND_PARAM, REPEAT_PARAMETER, OpenApiParameter("Idempotency-Key", str, OpenApiParameter.HEADER)])
    def post(self, request, *args, **kwargs):
        return super().post(request, *args, **kwargs)

    @transaction.atomic
    def perform_create(self, serializer):
        makerspace_id = self.kwargs["makerspace_id"]
        makerspace = require_tobuy(_scoped_makerspace(self.request.user, makerspace_id))
        if not access.can_use(self.request.user, makerspace_id):
            raise PermissionDenied()
        # An admin naming no stream lands on a stream whose switch is on.
        on = tobuy_kinds_on(makerspace)
        kind = access.derive_kind(
            self.request.user,
            makerspace_id,
            self.request.query_params.get("kind") or (on[-1] if on else None),
        )
        # A parent whose switch is off takes no new rows (#97, C-9).
        require_capability(makerspace, tobuy_key(kind))
        # fix839: re-check the parent switch under the makerspace row lock, inside this transaction, so a
        # concurrent switch-off cannot leave a row behind for a stream that is now off.
        require_capability_locked(makerspace, tobuy_key(kind))
        machine_type = serializer.validated_data.get("machine_type")
        actor = self.request.user
        access.validate_machine_type(actor, makerspace_id, kind, machine_type)
        key = self.request.headers.get("Idempotency-Key", "").strip()
        retry_meta = {}
        if key:
            from apps.audit.models import AuditLog
            from apps.payments.exceptions_refunds import RefundCaseConflict

            if len(key) > 64:
                raise ValidationError({"code": "idempotency_key_invalid", "detail": gettext("The Idempotency-Key is too long.")})
            payload = {**serializer.validated_data, "machine_type": getattr(machine_type, "pk", None), "kind": kind}
            key_hash = salted_hmac("procurement-create-key", key, algorithm="sha256").hexdigest()
            digest = salted_hmac("procurement-create-intent", repr(sorted(payload.items())), algorithm="sha256").hexdigest()
            prior = AuditLog.objects.filter(makerspace=makerspace, actor=actor, target_type="procurement.tobuyitem",
                                            action="procurement.item_added", meta__retry_key=key_hash).first()
            if prior is not None:
                if prior.meta["retry_digest"] != digest:
                    raise RefundCaseConflict(gettext("That Idempotency-Key was used for a different purchase."),
                                             "idempotency_conflict")
                serializer.instance = get_object_or_404(access.scope_items(_scoped_items(actor), actor, makerspace_id),
                                                        pk=prior.target_id)
                # `self.headers` go out with the answer.
                mark_repeat(self.headers, repeated(serializer.instance, prior.created_at))
                return
            retry_meta = {"retry_key": key_hash, "retry_digest": digest}
        currencies = cost_currencies(ToBuyItem(makerspace=makerspace), serializer.validated_data)
        item = serializer.save(makerspace=makerspace, kind=kind, created_by=actor, **currencies)
        stamp_progress(item, actor)
        audit.record(actor, "procurement.item_added", makerspace=makerspace, target=item, meta=retry_meta)


def ever_received(item):
    """A cancelled purchase keeps ``received_at``: money was spent, so its record stays."""
    return item.status == ToBuyItem.Status.RECEIVED or item.received_at is not None


def _refuse_if_settled(item, code, blocker, force=False):
    """Typed 409 (decision 1139, B2/B3): a purchase already moved to inventory (or, for delete, received) is settled."""
    if not force and item.moved_to_inventory_at is None:
        return
    from apps.inventory.tracking_conversion_blockers import TrackingConversionRefused
    raise TrackingConversionRefused(
        code,
        gettext("This purchase is already received or moved to inventory; its status and receipts are a record of money spent."),
        [{"code": blocker, "detail": "", "count": 1}],
    )


@extend_schema(tags=["Procurement"])
class ToBuyDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = ToBuyItemSerializer
    permission_classes = [IsActiveStaff]
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        makerspace_id = _scoped_items(self.request.user).filter(
            pk=self.kwargs.get("pk")
        ).values_list("makerspace_id", flat=True).first()
        queryset = receipt_queryset_related(_scoped_items(self.request.user))
        if makerspace_id is None:
            return queryset.none()
        return access.scope_items(
            queryset,
            self.request.user,
            makerspace_id,
        )

    def get_object(self):
        try:
            obj = super().get_object()
        except Http404:
            # Stream authority gets a precise refusal. Machine-type scope still conceals rows.
            item = ToBuyItem.objects.select_related("makerspace").filter(pk=self.kwargs["pk"]).first()
            if item is not None and item.kind not in access.viewable_kinds(self.request.user, item.makerspace_id):
                deny_local(self.request.user, item.makerspace_id,
                           before=lambda _id: require_feature(item.makerspace, tobuy_key(item.kind)))
            raise Http404 from None
        require_item_switch(obj)
        return get_object_or_404(
            access.scope_items(
                receipt_queryset_related(_scoped_items(self.request.user)),
                self.request.user,
                obj.makerspace_id,
            ),
            pk=obj.pk,
        )

    def _assert_can_manage(self, item):
        if not access.can_manage_kind(self.request.user, item.makerspace_id, item.kind):
            raise PermissionDenied()

    @extend_schema(summary="Retrieve a to-buy item", responses={200: ToBuyItemSerializer, **PROCUREMENT_ERROR_RESPONSES})
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(summary="Update a to-buy item", request=ToBuyItemSerializer, responses={200: ToBuyItemSerializer, **PROCUREMENT_ERROR_RESPONSES})
    def patch(self, request, *args, **kwargs):
        return super().patch(request, *args, **kwargs)

    @extend_schema(summary="Delete a to-buy item", responses={204: None, **PROCUREMENT_ERROR_RESPONSES})
    def delete(self, request, *args, **kwargs):
        return super().delete(request, *args, **kwargs)

    @transaction.atomic
    def perform_update(self, serializer):
        # Re-read the status under the lock: concurrent PATCHes must observe one
        # received edge, and its audit/write must commit before any alert is sent.
        lock_makerspaces((serializer.instance.makerspace_id,), role="write")
        serializer.instance = get_object_or_404(
            _scoped_items(self.request.user).select_for_update(), pk=serializer.instance.pk,
        )
        # Recheck the CURRENT stream/type as well as the requested new values.
        # Otherwise a concurrent retag could let a stale serializer move another
        # team's item back into this actor's scope and emit its received alert.
        get_object_or_404(access.scope_items(
            _scoped_items(self.request.user), self.request.user, serializer.instance.makerspace_id,
        ), pk=serializer.instance.pk)
        require_item_switch(serializer.instance)
        self._assert_can_manage(serializer.instance)
        item = serializer.instance
        changes = serializer.validated_data
        item._purchase_recorded = purchase_recorded(item, lock=True)
        if item._purchase_recorded and any(
            key in changes and changes[key] != getattr(item, key) for key in ("status", "actual_unit_cost")
        ):
            _refuse_if_settled(item, "purchase_recorded", "ledger_entry", force=True)
        if "actual_unit_cost" in changes and changes["actual_unit_cost"] != item.actual_unit_cost:
            access.require_own_unit(self.request.user, item)  # what was spent, as "bought" records it
        if "status" in changes and changes["status"] != item.status:
            _refuse_if_settled(serializer.instance, "purchase_moved_to_inventory", "status")
            if changes["status"] == ToBuyItem.Status.RECEIVED:
                access.require_own_unit(self.request.user, item)  # the same step as "bought"
            if ever_received(item) and changes["status"] in OPEN:
                # Going back would reopen the delete that receiving closed (decision 2209).
                _refuse_if_settled(item, "purchase_received_status_locked", "received", force=True)
        machine_type = changes.get("machine_type", item.machine_type)
        access.validate_machine_type(self.request.user, item.makerspace_id, item.kind, machine_type)
        access.validate_machine_type_provenance(serializer.instance, machine_type)
        previous_status = item.status
        item = serializer.save(**cost_currencies(item, changes))
        stamp_progress(item, self.request.user, previous_status)
        if item.status == ToBuyItem.Status.CANCELLED != previous_status:
            decline(item)
        audit.record(self.request.user, "procurement.item_updated", makerspace=item.makerspace, target=item, meta={
            "previous_status": previous_status, "status": item.status, "quantity": item.quantity,
            "estimated_unit_cost": str(item.estimated_unit_cost) if item.estimated_unit_cost is not None else None,
            "estimated_currency": item.estimated_currency,
            "actual_unit_cost": str(item.actual_unit_cost) if item.actual_unit_cost is not None else None,
            "actual_currency": item.actual_currency,
        })
        if previous_status != item.status and item.status == ToBuyItem.Status.RECEIVED:
            from apps.procurement.notifications import notify_stock
            notify_stock(item, "procurement_received")

    @transaction.atomic
    def perform_destroy(self, instance):
        actor = self.request.user
        get_object_or_404(lock_makerspace_rows((instance.makerspace_id,), role="write", no_key=True))
        instance = get_object_or_404(access.scope_items(
            _scoped_items(actor), actor, instance.makerspace_id,
        ).select_for_update(), pk=instance.pk)
        require_item_switch(instance)
        self._assert_can_manage(instance)
        if purchase_recorded(instance, lock=True):
            _refuse_if_settled(instance, "purchase_recorded", "ledger_entry", force=True)
        if ever_received(instance) or instance.moved_to_inventory_at is not None:
            # Receipts are evidence of money spent: a bought purchase is never deleted with them.
            _refuse_if_settled(instance, "purchase_received_cannot_delete", "received", force=True)
        audit.record(actor, "procurement.item_removed", makerspace=instance.makerspace, target=instance)
        if is_open(instance):
            decline(instance)
        instance.delete()


__all__ = [
    "KIND_PARAM",
    "PROCUREMENT_ERROR_RESPONSES",
    "STATUS_PARAM",
    "ToBuyDetailView",
    "ToBuyListCreateView",
    "receipt_queryset_related",
]
