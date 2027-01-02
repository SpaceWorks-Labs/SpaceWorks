"""Whether the record of an erased guest may go, or stays because somebody else still knows the person (decision 2363).

One space decides about its own data only. The rows of every space are therefore asked, whatever space the caller is bound
to: when a space approves, and every day before the account purge, because another space can get to know the person in
between, or can be the last one to let go. Without an answer the record stays.

Only a purge that such an approval set is ever called off. Whoever asked for the deletion of their own account, here or on
the deployment they were imported from, is purged whatever other spaces hold (decision 2387).
"""

import logging
from uuid import uuid4

from django.core.cache import cache
from django.db import transaction
from django.db.models import F, Max, Q
from django.utils import timezone

from apps.accounts.authority_notice_signals import lock_access_user
from apps.accounts.models import SocialIdentity, User
from apps.audit import services as audit

logger = logging.getLogger(__name__)
#: Written with the deletion dates and nowhere else, so it says for certain that a guest erasure set this purge. It stays on
#: the person when the approving space is gone, and an import never carries it.
GUEST_MARK, INACTIVE_MARK = "deleted_guest_", "deleted_guest_off_"
#: In the same column while the record stays: some space erased this guest. The approval goes with its space, this does not.
#: It never starts a deletion by itself and never looks like one; an own deletion writes over it.
KEPT_MARK = "erased_guest"
KEPT_PER_RUN, KEPT_POSITION = 500, "guest-record-kept-position"
KEPT_POSITION_SECONDS = 30 * 24 * 3600  # a lost position only restarts the round


def only_known_to(user, makerspace_ids):
    """A walk-in contact without a sign-in that no space outside ``makerspace_ids`` and no organization still knows.

    A space that erased the person since and wrote nothing new about them does not know them any more. An organization
    records no erasure, so its membership always counts. Open business in any space, ``makerspace_ids`` included, keeps the
    record: ending a paid pass opens a refund, and the person must still be reached about it."""
    from apps.accounts.account_deletion_discovery import alias_tenant_ids, organization_ids
    from apps.accounts.guest_rows import knows_again
    from apps.events.profile_photos.purge_scope import purge_dependency_scope
    from apps.tenant_rls.context import current

    if (not user.is_walk_in or user.account_kind != "member" or user.has_usable_password() or user.email_verified_at
            or SocialIdentity.objects.filter(user=user).exists()):
        return False
    with purge_dependency_scope():
        binding = current()
        if binding is not None and not binding.capability:
            return False  # only some spaces are visible: never read that as "nobody else"
        if organization_ids(user) or _open_business(user):
            return False
        others = alias_tenant_ids(user) - makerspace_ids
        erased = _erased_at(user) if others else {}
        return all(space in erased and not knows_again(user, space, erased[space]) for space in sorted(others))


def _open_business(user):
    """A charge, refund, loan, booking or job of the person is open in some space."""
    from apps.accounts.account_deletion_blockers import open_obligations
    from apps.accounts.staff_identity import actor_ids_for
    return any(open_obligations(sorted(actor_ids_for(user)), timezone.now()).values())


def _approved():
    from apps.makerspaces.models import MembershipErasureRequest
    return MembershipErasureRequest.objects.filter(
        holder__isnull=False, decided_at__isnull=False, status=MembershipErasureRequest.Status.APPROVED)


def _erased_at(user):
    """When each space last erased this person: ``{space id: time}``, from the recorded approvals only. A walk-in can have
    been a member of a space too, and then the request names the membership."""
    from apps.makerspaces.models import MembershipErasureRequest
    rows = MembershipErasureRequest.objects.filter(
        Q(holder=user) | Q(membership__user=user), status=MembershipErasureRequest.Status.APPROVED, decided_at__isnull=False)
    return dict(rows.order_by().values_list("makerspace_id").annotate(last=Max("decided_at")))


def _deciding_spaces(user):
    """The space whose approval set this purge, while it still exists."""
    rows = _approved().filter(holder=user, decided_at=user.deletion_requested_at)
    return set(rows.values_list("makerspace_id", flat=True))


def set_purge(user, now):
    """Hand the record to the account purge. The caller holds the person and asked ``only_known_to``."""
    user.deletion_username = (GUEST_MARK if user.is_active else INACTIVE_MARK) + uuid4().hex
    user.is_active = False
    user.deletion_requested_at = user.deletion_purge_after = now
    user.save(update_fields=["is_active", "deletion_username", "deletion_requested_at", "deletion_purge_after"])


def mark_kept(user):
    """The approval erased what the space held, and the record stays: ``settle_guests`` asks about it from now on. Never
    touches a deletion that is already set."""
    if not user.deletion_requested_at and user.is_walk_in:
        user.deletion_username = KEPT_MARK
        user.save(update_fields=["deletion_username"])


def keep_if_known(user):
    """True when the pending purge of a guest's record was called off. The caller holds the person ``FOR UPDATE``, which
    keeps out new rows that name them. What the approving space held is erased already and stays erased."""
    if not user.deletion_requested_at or user.account_purged_at:
        return False
    spaces = _deciding_spaces(user)
    if not spaces and not user.deletion_username.startswith(GUEST_MARK):
        return False  # nothing says that a guest erasure set it: the person's own request is carried out
    if only_known_to(user, spaces):
        return False
    from apps.accounts.models_account_purge import AccountPurgeProgress
    AccountPurgeProgress.objects.filter(user=user).delete()  # a later erasure starts from the beginning
    user.is_active, user.deletion_username = not user.deletion_username.startswith(INACTIVE_MARK), KEPT_MARK
    user.deletion_requested_at = user.deletion_purge_after = user.purge_started_at = None
    user.save(update_fields=["is_active", "deletion_username", "deletion_requested_at", "deletion_purge_after",
                             "purge_started_at"])
    audit.record(None, "account.restored", target=user, meta={"method": "known_elsewhere"})
    return True


def _let_go(user):
    """A guest whom every space erased, or whose last other space is gone: no approval is left that could ask."""
    if user.deletion_requested_at or not user.is_walk_in or not only_known_to(user, set()):
        return
    now = timezone.now()
    set_purge(user, now)
    audit.record(None, "account.deletion_requested", target=user, meta={"purge_after": now.isoformat()})


def _next_kept(rows):
    """The next page of the guests whose record stayed, after the last one of the run before, and round again. The position
    only spreads the work: without it a run starts at the first guest."""
    after = cache.get(KEPT_POSITION, 0)
    page = list(rows.filter(pk__gt=after).order_by("pk").values_list("pk", flat=True)[:KEPT_PER_RUN])
    if after and len(page) < KEPT_PER_RUN:
        page += rows.filter(pk__lte=after).order_by("pk").values_list("pk", flat=True)[:KEPT_PER_RUN - len(page)]
    cache.set(KEPT_POSITION, page[-1] if page else 0, timeout=KEPT_POSITION_SECONDS)
    return page


def settle_guests(counts):
    """Before the daily purge ends or removes anything. Returns the guests whose question failed: nothing of theirs ends."""
    people = User.objects.filter(account_kind="member", account_purged_at__isnull=True)
    pending = people.filter(deletion_purge_after__lte=timezone.now()).filter(
        Q(deletion_username__startswith=GUEST_MARK)
        | Q(pk__in=_approved().filter(decided_at=F("holder__deletion_requested_at")).values("holder_id")))
    kept = people.filter(is_walk_in=True, deletion_requested_at__isnull=True).filter(
        Q(deletion_username=KEPT_MARK) | Q(pk__in=_approved().values("holder_id")))
    failed = set()
    # A pending purge is always asked about, or it would go on without an answer.
    for ids, step in ((list(pending.values_list("pk", flat=True)), keep_if_known), (_next_kept(kept), _let_go)):
        for pk in ids:
            try:
                with transaction.atomic():
                    # Spaces before the person: a step that ends a deletion writes `is_active`, which asks for them.
                    person = lock_access_user(pk, no_key=False)
                    if person is not None:
                        step(person)
            except Exception as exc:
                failed.add(pk)
                counts["failed"] += 1
                logger.warning("guest_record_question_failed", extra={"user_id": pk, "error_type": type(exc).__name__})
    return failed | set(User._base_manager.filter(merged_into__in=failed).values_list("pk", flat=True))
