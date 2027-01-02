"""Analytics connection services: describe, update, create/rotate/revoke the login, embed.

Every create, rotate, revoke and view of the credentials, every connection change and every
dashboard opened is audited with literal actions. Audit metadata names fields, the role and
the dashboard number; it never carries a URL, a secret or a password. The password is
returned once, by create and rotate, and is only ever stored as ciphertext.
"""

from django.utils.translation import gettext
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts import pii_presentation, rbac
from apps.audit.models import AuditLog
from apps.audit.services import record
from apps.core.lock_order import lock_makerspaces
from apps.makerspaces.member_unit_scope import holds_space_wide

from . import embedding, provisioning
from .catalogue.registry import VIEWS_VERSION
from .grafana_validation import uses_metabase
from .models import AnalyticsConnection, PlatformAnalyticsConnection, validate_dashboards


class AnalyticsError(Exception):
    status = 409

    def __init__(self, code, detail):
        super().__init__(detail)
        self.code, self.detail = code, detail


def _row(scope, *, lock=False):
    from apps.core.lock_order import lock_makerspaces

    if scope.platform:
        PlatformAnalyticsConnection.load()
        platform_rows = PlatformAnalyticsConnection.objects.filter(singleton=True)
        return (platform_rows.select_for_update() if lock else platform_rows).get()
    queryset = AnalyticsConnection.objects.filter(makerspace=scope.makerspace)
    if lock:
        lock_makerspaces((scope.makerspace.pk,), role="write")
        queryset = queryset.select_for_update()
    if lock:
        AnalyticsConnection.objects.get_or_create(makerspace=scope.makerspace)
        return queryset.get()
    row = queryset.first()
    if row is None:
        with transaction.atomic():
            lock_makerspaces((scope.makerspace.pk,), role="write")
            row, _ = AnalyticsConnection.objects.get_or_create(makerspace=scope.makerspace)
    return row


def existing_row(scope):
    """The connection a read path serves, by pure lookup: a GET never creates the singleton row.

    With no row yet, an unsaved default stands in (provider metabase, nothing configured), so the caller
    answers the documented 409 `analytics_not_configured` / `grafana_not_enabled` without any write.
    Creation stays on the explicit settings write path (`_row`).
    """
    if scope.platform:
        return PlatformAnalyticsConnection.objects.filter(singleton=True).first() or PlatformAnalyticsConnection(singleton=True)
    return (AnalyticsConnection.objects.filter(makerspace=scope.makerspace).first()
            or AnalyticsConnection(makerspace=scope.makerspace))


def summary(scope, row=None):
    row = row or existing_row(scope)
    from .db_sync import failed_views

    available, reason = provisioning.availability()
    return {
        "available": available, "reason": reason, "views_version": VIEWS_VERSION, "provider": row.provider,
        "configured": bool(uses_metabase(row.provider) and row.metabase_url and row.embed_secret),
        "dashboards": list(row.dashboards or []), "views_failed": failed_views() if available else [],
    }


def describe(scope, actor):
    """The manager view of the connection (never a secret). Audited as a credentials view."""
    row = existing_row(scope)
    login_exists = provisioning.login_exists(row.login_role)
    from apps.core.lock_order import lock_makerspaces

    with transaction.atomic():
        if scope.makerspace is not None:
            lock_makerspaces((scope.makerspace.pk,), role="write")
        record(actor, "analytics.credentials_viewed", makerspace=scope.makerspace,
               target=row if row.pk else None, meta={"scope": scope.label, "role": row.login_role or ""})
    return {
        **summary(scope, row),
        "metabase_url": row.metabase_url,
        "embed_secret_set": bool(row.embed_secret),
        "show_member_details": None if scope.platform else row.show_member_details,
        "login": {"role": row.login_role, "exists": login_exists,
                  "created_at": row.login_created_at, "rotated_at": row.login_rotated_at,
                  "narrow_maker": _narrow_maker(scope, actor, row)},
        "database": provisioning.connection_details(platform=scope.platform),
    }


def _narrow_maker(scope, reader, row):
    """For a whole-space reader: who last set the login's password without whole-space authority."""
    if scope.platform or not row.login_role:
        return ""
    space_id, needed = scope.makerspace.pk, (rbac.Action.MANAGE_MAKERSPACE,)
    if not holds_space_wide(reader, space_id, needed):
        return ""
    entry = AuditLog.objects.filter(
        makerspace_id=space_id, action__in=("analytics.login_created", "analytics.login_rotated"),
    ).select_related("actor").order_by("-id").first()
    maker = entry.actor if entry else None
    if maker is None or holds_space_wide(maker, space_id, needed):
        return ""
    return maker.get_full_name() or maker.username


def update(scope, actor, data):
    from contextlib import nullcontext

    from apps.tenant_migration.gate_runtime import tenant_write

    changed = []
    # A space's connection is tenant data: it participates in the tenant gate like telemetry does.
    gate = nullcontext() if scope.platform else tenant_write(scope.makerspace.pk)
    with gate, transaction.atomic():
        row = _row(scope, lock=True)
        if "metabase_url" in data:
            try:
                url = embedding.normalize_site_url(data["metabase_url"])
            except embedding.EmbedUrlInvalid as exc:
                raise ValidationError({"metabase_url": [str(exc)]}) from None
            if url != row.metabase_url:
                if url and not row.metabase_url and not scope.platform:  # a NEW connection (decision 284)
                    from apps.managed_hosting.extra_quotas import check_extra_quota
                    check_extra_quota(scope.makerspace, "analytics_connections")
                row.metabase_url, changed = url, [*changed, "metabase_url"]
        if "embed_secret" in data:
            secret = (data["embed_secret"] or "").strip()
            if secret and len(secret) < 32:
                raise ValidationError({"embed_secret": [gettext("The Metabase embedding secret is at least 32 characters.")]})
            if secret or row.embed_secret:
                if secret:
                    row.set_embed_secret(secret)
                else:
                    row.embed_secret = ""
                changed.append("embed_secret")
        if "dashboards" in data:
            dashboards = [{"id": entry["id"], "title": entry["title"].strip()} for entry in data["dashboards"]]
            validate_dashboards(dashboards)
            if dashboards != row.dashboards:
                row.dashboards, changed = dashboards, [*changed, "dashboards"]
        if "provider" in data and data["provider"] != row.provider:
            row.provider, changed = data["provider"], [*changed, "provider"]
        if "show_member_details" in data and not scope.platform:
            if bool(data["show_member_details"]) != row.show_member_details:
                if data["show_member_details"]:
                    pii_presentation.require_pii_access(actor, scope.makerspace.pk)
                row.show_member_details, changed = bool(data["show_member_details"]), [*changed, "show_member_details"]
        if changed:
            row.save()
            record(actor, "analytics.connection_updated", makerspace=scope.makerspace, target=row, meta={
                "scope": scope.label, "fields": sorted(changed),
                "show_member_details": row.show_member_details if "show_member_details" in changed else None,
            })
    return describe(scope, actor)


def _require_available():
    available, reason = provisioning.availability()
    if not available:
        raise AnalyticsError("analytics_not_available",
                             "Analytics logins are not available on this hosting: the database owner cannot create "
                             "roles." if reason == "not_available_on_hosting" else
                             "Analytics logins are not available on this deployment.")


def _credentials(scope, row, password):
    return {"role": row.login_role, "password": password,
            **provisioning.connection_details(platform=scope.platform)}


def _set_login(scope, actor, *, rotate):
    _require_available()
    makerspace_id = None if scope.platform else scope.makerspace.pk
    if makerspace_id is not None:  # the login reads member names whenever the switch is on
        pii_presentation.require_pii_access(actor, makerspace_id)
    with transaction.atomic():
        row = _row(scope, lock=True)
        if rotate and not row.login_role:
            raise AnalyticsError("analytics_login_missing", "There is no login to rotate; create one first.")
        if not rotate and row.login_role:
            raise AnalyticsError("analytics_login_exists", "A login already exists; rotate or revoke it.")
        role = row.login_role or provisioning.generate_login_name(makerspace_id)
        password = provisioning.new_password()
        try:
            provisioning.ensure_login(role, password, makerspace_id)
        except provisioning.ProvisioningFailed:
            raise AnalyticsError("analytics_login_failed",
                                 "Could not create the database login. Nothing was changed.") from None
        now = timezone.now()
        row.login_role = role
        row.set_login_password(password)
        if rotate:
            row.login_rotated_at = now
        else:
            row.login_created_at, row.login_rotated_at = now, None
        row.save()
        # One literal action per branch keeps both under the audit presentation catalogue.
        if rotate:
            record(actor, "analytics.login_rotated", makerspace=scope.makerspace, target=row,
                   meta={"scope": scope.label, "role": role, "password_shown": True})
        else:
            record(actor, "analytics.login_created", makerspace=scope.makerspace, target=row,
                   meta={"scope": scope.label, "role": role, "password_shown": True})
    return _credentials(scope, row, password)


def create_login(scope, actor):
    return _set_login(scope, actor, rotate=False)


def rotate_login(scope, actor):
    return _set_login(scope, actor, rotate=True)


def revoke_login(scope, actor):
    with transaction.atomic():
        row = _row(scope, lock=True)
        if not row.login_role:
            raise AnalyticsError("analytics_login_missing", "There is no login to revoke.")
        role = row.login_role
        available, _reason = provisioning.availability()
        if available:
            # Also clears a FixedRoleScope row a restore left behind without its role.
            try:
                provisioning.drop_login(role)
            except provisioning.ProvisioningFailed:
                raise AnalyticsError("analytics_login_failed",
                                     "Could not remove the database login. Nothing was changed.") from None
        elif provisioning.login_exists(role):
            _require_available()
        row.login_role, row.login_password = "", ""
        row.login_created_at = row.login_rotated_at = None
        row.save()
        record(actor, "analytics.login_revoked", makerspace=scope.makerspace, target=row,
               meta={"scope": scope.label, "role": role})


def require_window_for_names(scope, actor, row):
    """While member details are on, a dashboard shows names: making or opening one asks for the window."""
    if not scope.platform and row.show_member_details:
        pii_presentation.require_pii_access(actor, scope.makerspace.pk)


def embed(scope, actor, dashboard_id):
    row = existing_row(scope)
    if not (uses_metabase(row.provider) and row.metabase_url and row.embed_secret):
        raise AnalyticsError("analytics_not_configured", "Metabase is not connected yet.")
    if dashboard_id not in {entry["id"] for entry in row.dashboards or []}:
        raise AnalyticsError("analytics_dashboard_unknown", "That dashboard is not listed for this space.")
    require_window_for_names(scope, actor, row)
    url, expires_at = embedding.dashboard_url(row.metabase_url, row.get_embed_secret(), dashboard_id)
    with transaction.atomic():
        if scope.makerspace is not None:  # this read writes a receipt: the space takes it like any other write
            lock_makerspaces((scope.makerspace.pk,), role="write")
        record(actor, "analytics.dashboard_viewed", makerspace=scope.makerspace, target=row,
               meta={"scope": scope.label, "dashboard": dashboard_id})
    return {"url": url, "expires_at": expires_at}
