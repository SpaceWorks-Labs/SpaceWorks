from django.utils.translation import gettext
from django.db import IntegrityError, transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import generics
from rest_framework.exceptions import ValidationError

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, gate_local_space, require_action
from apps.admin_api.serializers_inventory import CategoryAdminSerializer
from apps.audit import services as audit
from apps.core.lock_order import lock_makerspaces
from apps.inventory.models import Category
from apps.makerspaces.guards import require_module
from apps.openapi_errors import errors


@extend_schema(tags=["Admin inventory"], summary="List or create inventory categories")
class CategoryListCreateView(generics.ListCreateAPIView):
    serializer_class = CategoryAdminSerializer
    permission_classes = [IsActiveStaff]

    def get_queryset(self):
        makerspace_id = self.kwargs["makerspace_id"]
        gate_local_space(self.request.user, rbac.Action.VIEW_INVENTORY, makerspace_id, "public_inventory")
        return (
            Category.objects.filter(makerspace_id=makerspace_id)
            .annotate(product_count=Count("products"))
            .order_by("display_order", "name")
        )

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["makerspace_id"] = self.kwargs["makerspace_id"]
        return context

    def create(self, request, *args, **kwargs):
        # Before validation: the duplicate-slug check reads the space named in the URL.
        gate_local_space(request.user, rbac.Action.EDIT_INVENTORY, self.kwargs["makerspace_id"], "public_inventory")
        return super().create(request, *args, **kwargs)

    @transaction.atomic
    def perform_create(self, serializer):
        makerspace_id = self.kwargs["makerspace_id"]
        lock_makerspaces((makerspace_id,), role="write")
        gate_local_space(self.request.user, rbac.Action.EDIT_INVENTORY, makerspace_id, "public_inventory")
        try:
            with transaction.atomic():
                instance = serializer.save(makerspace_id=makerspace_id)
        except IntegrityError:
            raise ValidationError(
                {
                    "slug": gettext("A category with this slug already exists in this makerspace.")
                }
            )
        audit.record(
            self.request.user,
            "category.created",
            makerspace=instance.makerspace,
            target=instance,
        )


@extend_schema_view(
    get=extend_schema(responses={200: CategoryAdminSerializer, **errors(401, 403, 404)}),
    patch=extend_schema(responses={200: CategoryAdminSerializer, **errors(400, 401, 403, 404)}),
    delete=extend_schema(responses={204: None, **errors(401, 403, 404)}),
)
@extend_schema(tags=["Admin inventory"], summary="Retrieve, update, or delete inventory category")
class CategoryDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = CategoryAdminSerializer
    permission_classes = [IsActiveStaff]
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return rbac.scope_by_action_or_local_staff(
            self.request.user,
            rbac.Action.VIEW_INVENTORY,
            Category.objects.select_related("makerspace").annotate(
                product_count=Count("products")
            ),
        )

    def get_object(self):
        category = super().get_object()
        require_module(category.makerspace_id, "public_inventory")
        require_action(self.request.user, rbac.Action.VIEW_INVENTORY, category.makerspace_id)
        if self.request.method in {"PATCH", "DELETE"}:
            require_action(self.request.user, rbac.Action.EDIT_INVENTORY, category.makerspace_id)
        return category

    @transaction.atomic
    def perform_update(self, serializer):
        lock_makerspaces((serializer.instance.makerspace_id,), role="write")
        require_action(
            self.request.user,
            rbac.Action.EDIT_INVENTORY,
            serializer.instance.makerspace_id,
        )
        # The instance was read before the lock and save() writes every column: take the row and read it again.
        get_object_or_404(Category.objects.select_for_update(), pk=serializer.instance.pk)
        serializer.instance.refresh_from_db()
        try:
            with transaction.atomic():
                instance = serializer.save()
        except IntegrityError:
            raise ValidationError(
                {
                    "slug": gettext("A category with this slug already exists in this makerspace.")
                }
            )
        audit.record(
            self.request.user,
            "category.updated",
            makerspace=instance.makerspace,
            target=instance,
        )

    @transaction.atomic
    def perform_destroy(self, instance):
        lock_makerspaces((instance.makerspace_id,), role="write")
        require_action(
            self.request.user,
            rbac.Action.EDIT_INVENTORY,
            instance.makerspace_id,
        )
        detached_product_count = instance.products.count()
        category_id = instance.pk
        instance.delete()
        instance.pk = category_id  # Preserve the deleted row identity for the audit target.
        audit.record(
            self.request.user,
            "category.deleted",
            makerspace=instance.makerspace,
            target=instance,
            meta={"detached_product_count": detached_product_count},
        )
