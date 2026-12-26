"""Late source-gate resolution shared by every Django ModelAdmin."""

from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.contrib.admin.options import IncorrectLookupParameters
from django.db import transaction

from config.admin_confirm import posted_action, selects_across


def admit_spaces(ids):
    """Lock and admit the spaces a control-plane write touches. The caller holds a transaction."""
    from apps.core.lock_order import lock_makerspace_rows

    ids = tuple(set(ids) - {None})
    if ids:  # an archived space's rows may still be edited or cleared, as before
        list(lock_makerspace_rows(ids, role="write", no_key=True, archived_cleanup=ids))


class AdminSourceGateMixin:
    def admit_written_spaces(self, obj):
        """Admit the space ``obj`` belongs to (and the one it belonged to) until the write commits.

        Accounts are global and a space's own page takes its locks itself."""
        lookup = self.resolve_hidden_lookup()
        if lookup is None or self.model._meta.label in ("accounts.User", "makerspaces.Makerspace"):
            return
        value = obj
        for part in lookup.split("__"):
            value = getattr(value, part, None)
        ids = {value}
        if obj.pk is not None:
            ids.update(self.model._base_manager.filter(pk=obj.pk).values_list(lookup, flat=True))
        admit_spaces(ids)

    def save_model(self, request, obj, form, change):
        with transaction.atomic():
            self.admit_written_spaces(obj)
            super().save_model(request, obj, form, change)

    def delete_model(self, request, obj):
        with transaction.atomic():
            self.admit_written_spaces(obj)
            super().delete_model(request, obj)

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        if request.method == "POST":
            self._assert_source_gate(request, object_id=object_id)
        return super().changeform_view(request, object_id, form_url, extra_context)

    def delete_view(self, request, object_id, extra_context=None):
        if request.method == "POST" and self.model._meta.label != "makerspaces.Makerspace":
            self._assert_source_gate(request, object_id=object_id)
        return super().delete_view(request, object_id, extra_context)

    def changelist_view(self, request, extra_context=None):
        if request.method == "POST":
            from apps.tenant_migration.gate_policy import ADMIN_ACTION_EXEMPTIONS

            action = posted_action(request)
            action_target = f"{self.model._meta.label}.{action}"
            if action_target not in ADMIN_ACTION_EXEMPTIONS:
                selected = request.POST.getlist(ACTION_CHECKBOX_NAME)
                if action and selects_across(self, request):
                    try:
                        queryset = self.get_changelist_instance(request).get_queryset(request)
                    except IncorrectLookupParameters:
                        queryset = self.get_queryset(request)
                    self._assert_source_gate(request, queryset=queryset)
                elif selected:
                    self._assert_source_gate(
                        request,
                        queryset=self.model._default_manager.filter(pk__in=selected),
                    )
        return super().changelist_view(request, extra_context)

    def _assert_source_gate(self, request, *, object_id=None, queryset=None):
        from apps.tenant_migration.gate_runtime import assert_write_allowed
        from apps.space_controls.superadmin_bypass import confirm

        confirm(request.user)  # #195: a superadmin's write in a paused/read-only space is audited

        lookup = self.resolve_hidden_lookup()
        if lookup is None:
            return
        if queryset is None and object_id is not None:
            queryset = self.model._default_manager.filter(pk=object_id)
        if queryset is not None:
            makerspace_ids = queryset.order_by().values_list(lookup, flat=True).distinct()
            for makerspace_id in sorted({pk for pk in makerspace_ids if pk is not None}):
                assert_write_allowed(makerspace_id)
            return
        parts = lookup.split("__")
        form_field = parts[0].removesuffix("_id")
        raw = request.POST.get(parts[0]) or request.POST.get(form_field)
        if len(parts) > 1 and raw:
            try:
                field = self.model._meta.get_field(parts[0])
                makerspace_id = (
                    field.related_model._default_manager.filter(pk=raw)
                    .values_list("__".join(parts[1:]), flat=True)
                    .first()
                )
            except (AttributeError, TypeError, ValueError):
                return
            if makerspace_id is not None:
                assert_write_allowed(makerspace_id)
            return
        try:
            makerspace_id = int(raw)
        except (TypeError, ValueError):
            return
        if makerspace_id > 0:
            assert_write_allowed(makerspace_id)
