"""The lasting reminder after a recovery on the server (decision 2323).

The recovered superadmin has only a password until a second step is set up again. It stays optional
(decision 643), so the console reminds until that is done or the person chooses to go without it.
"""

from django.db import transaction

from apps.accounts import audit_events


def due(user):
    from apps.accounts.mfa_policy import credential, is_enrolled
    from apps.accounts.platform_authority import is_platform_superadmin

    if not is_platform_superadmin(user):
        return False
    row = credential(user)
    return bool(row and row.setup_reminder) and not is_enrolled(user, row)


@transaction.atomic
def dismiss(user):
    """The person's own choice, for their own account; audited once."""
    from apps.accounts.models_mfa import UserMFA

    if UserMFA.objects.filter(user=user, setup_reminder=True).update(setup_reminder=False):
        audit_events.record_auth_event(user, "auth.mfa_reminder_dismissed", target=user)
