"""Host-only recovery of a superadmin's lost second factors; the account returns to password sign-in.

Passkeys go too: one that is left keeps asking for a second step (``mfa_policy.is_enrolled``), which
nobody can answer in a restore's quarantine or after the web address changed.
"""

from django.utils.translation import gettext
import uuid

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.accounts import audit_events
from apps.accounts.models import User
from apps.accounts.models_mfa import UserMFA, MFAChallenge
from apps.accounts.models_webauthn import WebAuthnCeremony, WebAuthnCredential
from apps.accounts.services_tokens import blacklist_outstanding_tokens


@transaction.atomic
def reset_superadmin_mfa(user):
    user = User.objects.select_for_update().get(pk=user.pk)
    if not (user.is_superuser or user.role == User.Role.SUPERADMIN):
        raise PermissionDenied(gettext("Only an existing superadmin may use host MFA recovery."))
    row, _ = UserMFA.objects.get_or_create(user=user)
    row.secret, row.enabled_at, row.last_step = "", None, -1
    row.recovery_digests, row.version = [], uuid.uuid4()
    row.failed_attempts, row.held_until, row.setup_reminder = 0, None, True
    row.save()
    passkeys = WebAuthnCredential.objects.filter(user=user).delete()[0]
    WebAuthnCeremony.objects.filter(user=user, consumed_at__isnull=True).update(consumed_at=timezone.now())
    MFAChallenge.objects.filter(user=user).delete()
    blacklist_outstanding_tokens(user)
    audit_events.record_auth_event(user, "auth.mfa_host_recovered", target=user,
                                   meta={"source": "privileged_host_command", "passkeys_removed": passkeys})
