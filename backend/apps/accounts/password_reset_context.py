"""Live recovery namespaces (a person or the platform superadmin) and trusted destinations."""

from contextlib import contextmanager
from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction
from django.db.models import Q

from apps.accounts.models import User
from apps.accounts.restricted_admission import state_may_sign_in
from apps.accounts.staff_identity import context_label, account_q, is_person, platform_q


def recovery_origin(request):
    """Malformed or oversized browser headers never become trusted recovery input."""
    from apps.accounts.social_nonces import request_origin

    try:
        origin = request_origin(request)
    except (TypeError, ValueError):
        return ""
    return origin if len(origin) <= 512 else ""


def lock_recovery_account(account):
    """A concurrently deleted account is an unavailable recovery, never a 500."""
    from apps.accounts.credential_locks import lock_credentials

    if account is None:
        return None
    try:
        return lock_credentials(account)
    except ObjectDoesNotExist:
        return None


@contextmanager
def recovery_transaction(user):
    """Recovery is account-level (a person or the superadmin); no tenant gate is drained."""
    with transaction.atomic():
        yield


def resolve_account(identifier, *, context="member", makerspace=None):
    """``member`` = a person (by email); ``platform`` = the superadmin (username or email).
    The release-1 ``staff`` context resolves nothing."""
    if makerspace or context not in {"member", "platform"}:
        return None
    rows = User.objects.filter(account_q() if context == "member" else platform_q())
    if context == "member":
        return rows.filter(email__iexact=identifier).exclude(email="").first()
    return (rows.filter(username=identifier).first()
            or rows.filter(Q(email__iexact=identifier) & ~Q(email="")).first())


def recoverable(user, *, context, makerspace=None, origin=""):
    if not (user and context_label(user) == context and context in {"member", "platform"}
            and user.is_active and user.retired_at is None and not user.is_tenant_dump_stub
            and getattr(user, "merged_into_id", None) is None
            and state_may_sign_in(user)  # decision 361: a restricted person signs in to pay
            and not user.is_walk_in and user.email):
        return False
    from apps.accounts.principal_guards import is_anonymous_requester
    if is_anonymous_requester(user):
        return False
    if context == "member":
        return not (user.is_superuser or user.role == User.Role.SUPERADMIN)
    if not isinstance(origin, str) or len(origin) > 512:
        return False
    return origin in settings.PLATFORM_STAFF_ORIGINS


def reset_allowed(user, *, context, origin="", now=None):
    """Whether asking for a reset of this account mails anything: a reset code, or the link that restores it.

    ``request_password_reset`` decides by it, and so does whoever tells a person beforehand that a mail will come.
    """
    if context != "member":
        return bool(mail_available(context) and recoverable(user, context=context, origin=origin))
    from apps.accounts.account_restore import restorable

    return bool(is_person(user) and user.email and (
        restorable(user, now=now) or user.deletion_requested_at is None and recoverable(user, context=context)))


def mail_available(context):
    from apps.integrations.email import email_enabled, platform_email_configured
    return email_enabled() if context == "member" else platform_email_configured()


def reset_destination(user):
    """Where the platform superadmin's emailed recovery points (people use the member flow)."""
    base = (settings.PUBLIC_APP_BASE_URL or "").rstrip("/")
    return f"{base}/admin/reset-password?context=platform", "platform administration"
