"""Access-status confirmation at the model seam, shared by API, control and workflows."""
from django.db.models.signals import pre_save, post_save
from .models import User


def before(sender, instance, raw=False, update_fields=None, **kwargs):
    instance._notice_access_before = None
    fields = {"access_status", "is_active", "is_superuser", "role"}
    if raw or not instance.pk or (update_fields is not None and not fields.intersection(update_fields)):
        return
    instance._notice_access_before = User.objects.select_for_update().filter(pk=instance.pk).values(
        "access_status", "is_active", "is_superuser", "role").first()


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
