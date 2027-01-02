"""The category page of ``/control/``."""

from django.contrib import admin
from unfold.admin import ModelAdmin
from unfold.contrib.filters.admin import RelatedDropdownFilter

from apps.inventory.models import Category
from config.admin_access import SuperuserOnlyModelAdmin


@admin.register(Category)
class CategoryAdmin(SuperuserOnlyModelAdmin, ModelAdmin):
    list_display = ("name", "makerspace", "display_order", "slug")
    list_filter = (("makerspace", RelatedDropdownFilter),)
    search_fields = ("name", "slug", "makerspace__name")
    prepopulated_fields = {"slug": ("name",)}
    autocomplete_fields = ("makerspace",)
    ordering = ("display_order", "name")

    def get_readonly_fields(self, request, obj=None):
        return ("makerspace",) if obj is not None else ()
