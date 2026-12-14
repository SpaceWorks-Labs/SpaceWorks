"""Platform authority for lifecycle decisions, independent of the admin caller."""

from django.utils.translation import gettext
from django.core.exceptions import ValidationError

from apps.accounts.platform_authority import is_platform_superadmin


def require_platform_superadmin(actor):
    if not is_platform_superadmin(actor):
        raise ValidationError(
            gettext("Only an active platform superadmin can manage makerspace lifecycle."),
            code="platform_superadmin_required",
        )


def require_current_platform_superadmin(actor, *, lock=False):
    from apps.accounts.models import User

    require_platform_superadmin(actor)
    users = User.objects.all()
    if lock:
        users = users.select_for_update(no_key=True)
    current = users.filter(pk=actor.pk).first()
    require_platform_superadmin(current)
    return current
