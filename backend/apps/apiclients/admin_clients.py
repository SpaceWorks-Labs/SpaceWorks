import secrets

from django.contrib import admin, messages
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError as DRFValidationError
from unfold.admin import ModelAdmin

from apps.core.lock_order import lock_makerspace_rows
from apps.apiclients.admin_forms import ApiClientAdminForm, CLIENT_FIELDS
from apps.apiclients.models import ApiClient, ApiClientImportApproval, ApiKeyRequest
from apps.apiclients.notifications import notify_api_key_request_resolved
from apps.apiclients.scope_registry import LEGACY_SCOPE
from apps.apiclients.services import sync_makerspace_origins
from apps.audit import services as audit
from apps.integrations.outbound_names import require_for_scopes, require_window, settings_redirect_names
from apps.integrations.outbound_names_admin import NamesWindowAdminMixin
from apps.makerspaces import limits
from apps.makerspaces.admin_limits import CapacityAdminMixin
from config.admin_access import SuperuserOnlyModelAdmin



from apps.accounts.reauthentication_control import RecentReauthenticationAdminMixin
from django.utils.translation import gettext_lazy


@admin.register(ApiClient)
class ApiClientAdmin(NamesWindowAdminMixin, RecentReauthenticationAdminMixin, CapacityAdminMixin,
                     SuperuserOnlyModelAdmin, ModelAdmin):
    quota_key = "api_clients"
    form = ApiClientAdminForm
    search_fields = ("label", "client_id", "makerspace__name")
    list_display = (
        "label",
        "client_id",
        "makerspace",
        "makerspace_public_code",
        "is_active",
        "last_seen_at",
        "last_seen_ip",
        "created_at",
    )
    list_filter = ("is_active", "makerspace")
    readonly_fields = (
        "client_id",
        "makerspace_public_code",
        "makerspace_public_api_key",
        "created_by",
        "last_seen_at",
        "last_seen_ip",
        "created_at",
        "updated_at",
    )
    fields = (
        "label",
        "makerspace",
        "allowed_origins",
        "is_active",
        "telegram_group_chat_id",
        "telegram_bot_token",
        "smtp_host",
        "smtp_port",
        "smtp_username",
        "smtp_password",
        "smtp_use_tls",
        "smtp_use_ssl",
        "smtp_from_email",
        "edit_baseline",
        "client_id",
        "makerspace_public_code",
        "makerspace_public_api_key",
        "created_by",
        "last_seen_at",
        "last_seen_ip",
        "created_at",
        "updated_at",
    )

    def ask_names_window(self, user, form, cleaned):
        """This form also saves the space's mail server and Telegram room, and switches the client on."""
        space = cleaned.get("makerspace")
        if space is None:
            return
        if settings_redirect_names(space, form.integration_changes(cleaned)):
            require_window(user, space.pk)
        opened = form.instance.pk is None or {"is_active", "makerspace"} & set(form.changed_data)
        if opened and cleaned.get("is_active"):
            require_for_scopes(user, space.pk, form.instance.scopes)

    # Generate + reveal the secret once at creation.
    @transaction.atomic
    def save_model(self, request, obj, form, change):
        if change:
            makerspace_id = ApiClient.objects.values_list("makerspace_id", flat=True).get(pk=obj.pk)
            fields = set(form.changed_data) & set(CLIENT_FIELDS)
            destination_id = obj.makerspace_id if "makerspace" in fields else makerspace_id
            from apps.tenant_migration.gate_runtime import assert_write_allowed
            space_ids = {makerspace_id, destination_id} - {None}
            for pk in sorted(space_ids):
                assert_write_allowed(pk)
            spaces = {space.pk: space for space in lock_makerspace_rows(space_ids, role="write", no_key=True).order_by("pk")}
            current = ApiClient.objects.select_for_update().get(pk=obj.pk)
            if current.makerspace_id != makerspace_id:
                raise DjangoValidationError(gettext_lazy("The API client's makerspace changed. Reload it before editing."))
            source = spaces.get(makerspace_id)
            obj.makerspace = spaces.get(destination_id)
            before = {"makerspace_id": makerspace_id, "is_active": current.is_active}
            if "is_active" not in fields:
                obj.is_active = current.is_active
            if fields:
                obj.save(update_fields=[*sorted(fields), "updated_at"])
            moved = makerspace_id != destination_id
            settings_fields = [] if moved else self._save_makerspace_settings(obj, form)
            if moved:
                sync_makerspace_origins(source)
            audit.record(request.user, "api_client.updated",
                         makerspace=obj.makerspace, target=obj, meta={
                             "surface": "control", "before": before,
                             "after": {"makerspace_id": destination_id, "is_active": obj.is_active},
                             "fields": sorted(fields), "settings_fields": settings_fields,
                         })
        else:
            list(lock_makerspace_rows((obj.makerspace_id,), role="write", no_key=True))
            obj.created_by = request.user
            new_secret = secrets.token_urlsafe(32)
            obj.set_secret(new_secret)
            super().save_model(request, obj, form, change)
            settings_fields = self._save_makerspace_settings(obj, form)
            audit.record(request.user, "api_client.created",
                         makerspace=obj.makerspace, target=obj,
                         meta={"surface": "control", "settings_fields": settings_fields})
            messages.warning(
                request,
                f"Client secret for {obj.client_id} (shown once - copy it now): {new_secret}",
            )
        if not change or fields & {"makerspace", "is_active", "allowed_origins"}:
            sync_makerspace_origins(obj.makerspace)

    def delete_model(self, request, obj):
        self.delete_queryset(request, ApiClient.objects.filter(pk=obj.pk, makerspace_id=obj.makerspace_id))

    @transaction.atomic
    def delete_queryset(self, request, queryset):
        expected = dict(queryset.values_list("pk", "makerspace_id"))
        makerspaces = lock_makerspace_rows(set(expected.values()), role="write", no_key=True)
        spaces = {space.pk: space for space in makerspaces}
        rows = list(ApiClient.objects.select_for_update().filter(pk__in=expected).order_by("pk"))
        if any(expected[obj.pk] != obj.makerspace_id for obj in rows):
            raise DjangoValidationError(gettext_lazy("The API client's makerspace changed. Reload it before editing."))
        for obj in rows:
            audit.record(request.user, "api_client.deleted", makerspace=obj.makerspace, target=obj, meta={"surface": "control"})
        super().delete_queryset(request, ApiClient.objects.filter(pk__in=[obj.pk for obj in rows]))
        for makerspace in spaces.values():
            sync_makerspace_origins(makerspace)

    def _save_makerspace_settings(self, obj, form):
        if not obj.makerspace_id:
            return []
        makerspace = obj.makerspace
        text_fields = [
            "telegram_group_chat_id",
            "smtp_host",
            "smtp_username",
            "smtp_from_email",
        ]
        changes = (form.integration_changes(form.cleaned_data) if isinstance(form, ApiClientAdminForm)
                   else form.cleaned_data)
        written = []
        for field in text_fields:
            if field in changes:
                setattr(makerspace, field, changes[field] or "")
                written.append(field)
        if changes.get("telegram_bot_token"):
            makerspace.set_telegram_bot_token(changes["telegram_bot_token"])
            written.append("telegram_bot_token")
        if changes.get("smtp_password"):
            makerspace.set_smtp_password(changes["smtp_password"])
            written.append("smtp_password")
        if "smtp_port" in changes:
            makerspace.smtp_port = changes["smtp_port"] or 587
            written.append("smtp_port")
        for field in ("smtp_use_tls", "smtp_use_ssl"):
            if field in changes:
                setattr(makerspace, field, bool(changes[field]))
                written.append(field)
        if written:
            makerspace.save(update_fields=[*written, "updated_at"])
        return sorted(written)

    @admin.display(description=gettext_lazy("Makerspace code"))
    def makerspace_public_code(self, obj):
        return obj.makerspace.public_code if obj.makerspace_id else "-"

    @admin.display(description=gettext_lazy("Legacy public API key"))
    def makerspace_public_api_key(self, obj):
        return obj.makerspace.public_api_key if obj.makerspace_id else "-"


