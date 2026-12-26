"""Whether the record of an erased guest may go, or stays because somebody else still knows the person (decision 2363).

One space decides about its own data only. The rows of every space are therefore asked, whatever space the caller is bound
to, and they are asked twice: when the space approves and again when the account purge starts, because another space can
get to know the person in between. Without an answer the record stays.
"""

import logging

from django.utils import timezone

from apps.accounts.models import SocialIdentity, User
from apps.audit import services as audit

logger = logging.getLogger(__name__)


def only_known_to(user, makerspace_ids):
    """A walk-in contact without a sign-in that no space or organization outside ``makerspace_ids`` refers to."""
    from apps.accounts.account_deletion_discovery import alias_tenant_ids, organization_ids
    from apps.events.profile_photos.purge_scope import purge_dependency_scope
    from apps.tenant_rls.context import current

    if (not user.is_walk_in or user.account_kind != "member" or user.has_usable_password() or user.email_verified_at
            or SocialIdentity.objects.filter(user=user).exists()):
        return False
    with purge_dependency_scope():
        binding = current()
        if binding is not None and not binding.capability:
            return False  # only some spaces are visible: never read that as "nobody else"
        return not organization_ids(user) and alias_tenant_ids(user) <= makerspace_ids


def _deciding_spaces(user):
    """The space whose approval set this purge. An older approval says nothing about what that space wrote since."""
    from apps.makerspaces.models import MembershipErasureRequest
    return set(MembershipErasureRequest.objects.filter(
        holder=user, status=MembershipErasureRequest.Status.APPROVED, decided_at=user.deletion_requested_at,
    ).values_list("makerspace_id", flat=True))


def keep_if_known(user):
    """True when the pending purge of a guest's record was called off. The caller holds the person ``FOR UPDATE``, which
    keeps out new rows that name them. What the approving space held is erased already and stays erased."""
    if not user.deletion_requested_at or user.account_purged_at:
        return False
    spaces = _deciding_spaces(user)
    if not user.is_walk_in and not spaces:
        return False  # the person deleted their own account
    if only_known_to(user, spaces):
        return False
    from apps.accounts.models_account_purge import AccountPurgeProgress
    AccountPurgeProgress.objects.filter(user=user).delete()  # a later erasure starts from the beginning
    user.is_active, user.deletion_username = True, ""
    user.deletion_requested_at = user.deletion_purge_after = user.purge_started_at = None
    user.save(update_fields=["is_active", "deletion_username", "deletion_requested_at", "deletion_purge_after",
                             "purge_started_at"])
    audit.record(None, "account.restored", target=user, meta={"method": "known_elsewhere"})
    return True


def keep_known_guests():
    """Before the daily purge ends or removes anything. An error stops the caller's step, so nothing is ended either."""
    from django.db import transaction
    due = User.objects.filter(account_kind="member", is_walk_in=True, deletion_requested_at__isnull=False,
                              deletion_purge_after__lte=timezone.now(), account_purged_at__isnull=True)
    for pk in list(due.values_list("pk", flat=True)):
        with transaction.atomic():
            keep_if_known(User.objects.select_for_update().get(pk=pk))
