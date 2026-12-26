"""Category admin serializer, split out of serializers_inventory_products.py (300-line ceiling)."""
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils.text import slugify
from django.utils.translation import gettext
from rest_framework import serializers

from apps.core.lock_order import lock_makerspaces
from apps.inventory.models import Category


class CategoryAdminSerializer(serializers.ModelSerializer):
    slug = serializers.SlugField(required=False, allow_blank=True,
                                 max_length=Category._meta.get_field("slug").max_length)
    product_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Category
        fields = [
            "id",
            "makerspace",
            "name",
            "slug",
            "display_order",
            "loan_days",
            "max_renewals",
            "icon",
            "product_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "makerspace",
            "product_count",
            "created_at",
            "updated_at",
        ]

    def validate(self, attrs):
        makerspace_id = self.context.get("makerspace_id") or getattr(
            self.instance, "makerspace_id", None
        )
        name = attrs.get("name", getattr(self.instance, "name", None))
        provided_slug = (attrs.get("slug") or "").strip()
        if provided_slug:
            slug = provided_slug
        elif self.instance is not None and self.instance.slug:
            # PATCH that omits slug: the existing (possibly custom) one stays. It is not written back:
            # this copy was read before the lock, and another edit may have changed it since.
            attrs.pop("slug", None)
            return attrs
        else:
            slug = slugify(name or "")
        if not slug:
            raise serializers.ValidationError(
                {"slug": gettext("Provide a name that yields a valid slug.")}
            )
        duplicate = (
            Category.objects.filter(makerspace_id=makerspace_id, slug=slug)
            .exclude(pk=getattr(self.instance, "pk", None))
            .exists()
        )
        if duplicate:
            raise serializers.ValidationError(
                {
                    "slug": gettext("A category with this slug already exists in this makerspace.")
                }
            )
        attrs["slug"] = slug
        return attrs

    def update(self, instance, validated_data):
        # Write onto a FOR UPDATE re-read, not the copy loaded before validation, so a concurrent edit of the
        # same category is not overwritten by stale columns. The list annotation is carried over for the response.
        with transaction.atomic():
            lock_makerspaces((instance.makerspace_id,), role="write")
            locked = get_object_or_404(Category.objects.select_for_update(), pk=instance.pk)
            if not (locked.slug or validated_data.get("slug")):
                validated_data["slug"] = slugify(validated_data.get("name", locked.name))
            updated = super().update(locked, validated_data)
        updated.product_count = getattr(instance, "product_count", 0)
        return updated
