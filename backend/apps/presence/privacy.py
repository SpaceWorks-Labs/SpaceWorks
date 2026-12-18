"""Display consent is independent of profile publication consent."""
from django.http import Http404

from apps.core.lock_order import lock_makerspaces
from apps.accounts.staff_identity import has_staff_role
from apps.audit import services as audit
from apps.tenant_migration.gate_runtime import tenant_write
from .models import PresencePreference, PresenceSession, PresenceSettings
from .policy import require_account, require_enabled, require_staff


def settings_for(space):
    # Reads must remain reads (including while the tenant is frozen).
    from uuid import UUID
    return PresenceSettings.objects.filter(makerspace=space).first() or PresenceSettings(makerspace=space, display_version=UUID(int=0))


def update_settings(actor, space, values):
    with tenant_write(space.pk):
        require_staff(actor, space, settings=True)
        lock_makerspaces((space.pk,), role="write")
        row, _ = PresenceSettings.objects.get_or_create(makerspace=space)
        row = PresenceSettings.objects.select_for_update().get(pk=row.pk)
        changes = {}
        for field in ("show_names", "allow_personal_opt_out"):
            if field in values and getattr(row, field) != values[field]:
                changes[field] = {"before": getattr(row, field), "after": values[field]}
                setattr(row, field, values[field])
        if changes:
            row.save(update_fields=list(changes))
            audit.record(actor, "presence.settings_updated", makerspace=space, target=row, meta={"changes": changes})
        return row


def update_preference(account, space, hide_on_display):
    from .services import _lock_account
    with tenant_write(space.pk):
        require_account(account, space)
        # A preference is account-owned; it must not provision the space's settings row (decision 533).
        account, space = _lock_account(account, space, provision_settings=False)
        row, created = PresencePreference.objects.get_or_create(
            account=account, makerspace=space, defaults={"hide_on_display": hide_on_display})
        before = False if created else row.hide_on_display
        if not created and before != hide_on_display:
            row.hide_on_display = hide_on_display
            row.save(update_fields=["hide_on_display"])
        # Save each current row so the same transactional cache invalidation runs.
        for session in PresenceSession.objects.select_for_update().filter(
                account=account, makerspace=space, ended_at=None):
            session.hide_on_display = hide_on_display
            session.save(update_fields=["hide_on_display"])
        if created or before != hide_on_display:
            audit.record(account, "presence.preference_updated", makerspace=space, target=row, meta={
                "hide_on_display": {"before": before, "after": hide_on_display},
            })
        return row


def screen_privacy(account, space):
    return PresencePreference.objects.filter(account=account, makerspace=space, hidden_from_screens=True).exists()


def update_screen_privacy(account, space, hidden_from_screens):
    from .services import _lock_account

    with tenant_write(space.pk):
        account, space = _lock_account(account, space, provision_settings=False)
        require_enabled(space)
        if not has_staff_role(account, space.pk):
            raise Http404()
        row = PresencePreference.objects.filter(account=account, makerspace=space).first()
        if row is None:
            row = PresencePreference(account=account, makerspace=space)
        before = row.hidden_from_screens
        if before == hidden_from_screens:
            return before
        row.hidden_from_screens = hidden_from_screens
        row.save(update_fields=["hidden_from_screens"] if row.pk else None)
        audit.record(account, "presence.preference_updated", makerspace=space, target=row, meta={
            "hidden_from_screens": {"before": before, "after": hidden_from_screens},
        })
        return hidden_from_screens
