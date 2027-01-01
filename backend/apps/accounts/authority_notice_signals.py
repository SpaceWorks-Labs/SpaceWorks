"""Access-status confirmation at the model seam, shared by API, control and workflows."""
from django.db import transaction
from django.db.models.signals import pre_save, post_save
from .models import User


def before(sender, instance, raw=False, update_fields=None, **kwargs):
    instance._notice_access_before = None
    fields = {"access_status", "is_active", "is_superuser", "role"}
    if raw or not instance.pk or (update_fields is not None and not fields.intersection(update_fields)):
        return
    # A row that is only now being written (an import gives it its number first) had no access to confirm, and
    # locking for it would take the fences after the accounts the caller already holds.
    if instance._state.adding and not User._base_manager.filter(pk=instance.pk).exists():
        return
    previous = lock_access_user(instance.pk)
    if previous is not None:
        instance._notice_access_before = {field: getattr(previous, field) for field in fields}


def lock_access_user(user_id, *, no_key=True):
    """Lock authority notice tenants before the User row, through the caller's transaction."""
    from .staff_account_lifecycle import _access_notice_spaces, _lock_access_notice_spaces

    while True:
        spaces = _access_notice_spaces(user_id)
        with transaction.atomic():
            _lock_access_notice_spaces(spaces)
            previous = User.objects.select_for_update(no_key=no_key).filter(pk=user_id).first()
            if previous is None or _access_notice_spaces(user_id) <= spaces:
                return previous
            # Roll back the savepoint before admitting a newly discovered tenant.
            transaction.set_rollback(True)


def after(sender, instance, created=False, raw=False, **kwargs):
    old = instance.__dict__.pop("_notice_access_before", None)
    if raw:
        return
    if created:
        if instance.is_superuser or instance.role == "superadmin":
            from .authority_notices import platform_gain
            platform_gain(instance)
        return
    if old is None:
        return
    current = User.objects.filter(pk=instance.pk).values("access_status", "is_active", "is_superuser", "role").get()
    from .authority_notices import record
    if old["access_status"] != current["access_status"] or old["is_active"] != current["is_active"]:
        event = "access_restored" if current["access_status"] == "active" and current["is_active"] else "access_restricted"
        receipt = record(None, instance, event, revision=instance.access_status)
        from apps.organizations.authority_notices import access_changed
        access_changed(instance, receipt)
    was_admin = old["is_superuser"] or old["role"] == "superadmin"
    now_admin = current["is_superuser"] or current["role"] == "superadmin"
    if was_admin and not now_admin:
        record(None, instance, "staff_role_revoked", revision="platform")
    elif now_admin and not was_admin:
        from .authority_notices import platform_gain
        platform_gain(instance)


def register():
    pre_save.connect(before, sender=User, dispatch_uid="accounts.authority_notice.before", weak=False)
    post_save.connect(after, sender=User, dispatch_uid="accounts.authority_notice.after", weak=False)
