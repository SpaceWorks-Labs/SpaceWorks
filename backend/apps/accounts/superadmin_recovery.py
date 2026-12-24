"""The way back in for a superadmin who lost every second factor (decision 2289).

Only ``manage.py recover_superadmin`` calls this, from a shell on the server: whoever has that shell
already controls the installation. No view, task or admin action may import it, and it is no route
for staff or members (decision 2255): anyone but an active platform superadmin is refused.
"""

from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils.translation import gettext

from apps.accounts.platform_authority import is_platform_superadmin

LINK_TTL = timedelta(minutes=30)
NOTICE_EVENT = "superadmin_recovered"


class RecoveryRefused(Exception):
    """A safe reason to show in the terminal; nothing was changed."""


def sign_in_origin():
    """The address a superadmin may sign in at: the site itself when it is one of them."""
    allowed = [origin.rstrip("/") for origin in settings.PLATFORM_STAFF_ORIGINS]
    site = (settings.PUBLIC_APP_BASE_URL or "").rstrip("/")
    return site if site in allowed else next(iter(allowed), "")


def assert_recoverable(user):
    if not is_platform_superadmin(user):
        raise RecoveryRefused(gettext(
            "Only an active platform superadmin can be recovered this way. For staff and members use reset_mfa."))
    if not sign_in_origin():
        raise RecoveryRefused(gettext(
            "PLATFORM_STAFF_ORIGINS is empty in .env, so no sign-in link can be made. Set it to the web "
            "address of this server, apply the settings and run the command again."))


@transaction.atomic
def recover(user):
    """Clear every factor, end every session and token, and return a one-time sign-in address."""
    from apps.accounts import security_sign_in_link
    from apps.accounts.credential_revocation import revoke_all_credentials
    from apps.accounts.mfa_recovery import reset_superadmin_mfa
    from apps.accounts.models import User

    # Credentials first: it takes its locks in the shared order, before the account row.
    revoke_all_credentials(user, reason="auth.superadmin_host_recovery")
    user = User.objects.select_for_update().get(pk=user.pk)
    assert_recoverable(user)
    reset_superadmin_mfa(user)
    raw = security_sign_in_link.create(user, ttl=LINK_TTL, host=True)
    return f"{sign_in_origin()}/security/not-me#signin={raw}"


def tell_superadmins(user):
    """Mail every active superadmin, the recovered one included; the count is what was handed over."""
    from apps.backup.operator_notice import notify_superadmins

    text = gettext(
        "The sign-in of the superadmin %(username)s was recovered with a command on the server. Its "
        "authenticator, passkeys and recovery codes were removed, and it was signed out everywhere.\n\n"
        "If nobody you trust did this, someone else has access to the server: change the server's "
        "passwords and keys now, and check the audit log."
    ) % {"username": user.username}
    return notify_superadmins(gettext("Superadmin sign-in recovered on the server"), text, event=NOTICE_EVENT)
