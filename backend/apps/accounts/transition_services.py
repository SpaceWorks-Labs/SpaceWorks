"""The sole authorised transition from a walk-in person record to an account."""

from collections.abc import Callable
from datetime import datetime

from django.db import connection, transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.accounts.staff_identity import account_q, is_person
from apps.accounts.services_tokens import blacklist_outstanding_tokens
from apps.audit import services as audit
from apps.core.lock_order import lock_makerspaces

RevocationHook = Callable[[User, datetime], None]
CredentialWriter = Callable[[User], None]
_REVOCATION_HOOKS: dict[str, RevocationHook] = {}


class WalkInTransitionError(Exception):
    pass


def register_walk_in_revocation_hook(name: str, hook: RevocationHook) -> None:
    """Register claim-state revocation performed inside the transition transaction.

    The claim module must register one hook that revokes every unconsumed claim code,
    every live claim session, and every active presence row created through those claim
    sessions. The hook receives the locked user and transition timestamp, performs only
    database work, and must raise on incomplete revocation so the whole transition rolls
    back. It must not perform network, email, object-storage, or other external I/O while
    the user row lock is held.
    """
    if not name or not callable(hook):
        raise ValueError("A named callable revocation hook is required.")
    existing = _REVOCATION_HOOKS.get(name)
    if existing is not None and existing is not hook:
        raise RuntimeError(f"Walk-in revocation hook {name!r} is already registered.")
    _REVOCATION_HOOKS[name] = hook


def unregister_walk_in_revocation_hook(name: str) -> None:
    """Remove a hook during application teardown or isolated tests."""
    _REVOCATION_HOOKS.pop(name, None)


def lock_walk_in_tenants(user_id):
    from apps.makerspaces.models import MakerspaceMembership

    lock_makerspaces(MakerspaceMembership.all_tracks.filter(user_id=user_id).values_list("makerspace_id", flat=True), role="write")


def _end_staff_roles(actor, user):
    """No staff role survives the step from a record to an account: nobody proved whose record it was.

    ``grant_staff_role`` never gives one to a walk-in, but an imported record can hold one (backend-B07-r6 F1).
    A superadmin gives it again on purpose.
    """
    from apps.card_designs.staff_card_hooks import after_access_ended
    from apps.makerspaces.models import MakerspaceMembership

    rows = MakerspaceMembership.staff_tracks.select_for_update(of=("self",)).select_related("makerspace").filter(
        user=user, status="active").order_by("makerspace_id")
    for row in rows:
        row.status, row.revoked_at, row.revoked_by = "revoked", timezone.now(), actor
        row.revocation_reason = "The record became an account"
        row.save(update_fields=["status", "revoked_at", "revoked_by", "revocation_reason"])
        audit.record(actor, "staff_role.revoked", makerspace=row.makerspace, target=user,
                     meta={"membership_id": row.pk, "reason": row.revocation_reason})
        after_access_ended(actor, row)


def transition_walk_in_to_account(
    user: User,
    *,
    actor: User | None,
    credential_writer: CredentialWriter | None = None,
    handle: str | None = None,
    address_proven: bool = False,
) -> User:
    """Atomically transition ``user`` and revoke every pre-transition bearer.

    This is the only caller allowed to set the database GUC. Under the user row lock it
    clears the marker; invokes the claim hook contract (unconsumed codes, live sessions,
    and active claim-created presence); blacklists all SimpleJWT ``OutstandingToken``
    rows; revokes device grants and their refresh families; optionally performs a local
    credential write; and audits the transition. ``credential_writer`` exists for
    credential-creation surfaces such as Django admin and must perform database work
    only. Any failure rolls every part back together. An address the caller has not proven
    (``address_proven``) is dropped: staff typed it, so whoever owns that mailbox could
    otherwise take the account over with "Forgot password".
    """
    hooks = tuple(_REVOCATION_HOOKS.values())
    with transaction.atomic():
        lock_walk_in_tenants(user.pk)
        locked = User.objects.select_for_update().get(pk=user.pk)
        if not is_person(locked) or not locked.is_walk_in:
            raise WalkInTransitionError("This user is not a walk-in record.")

        with connection.cursor() as cursor:
            cursor.execute("SET LOCAL app.allow_walk_in_transition = 'on'")

        locked.is_walk_in = False
        if not address_proven or User.objects.filter(account_q(), email__iexact=locked.email).exists():
            locked.email = ""  # never proven, or already another account's: one address per account
        locked.save(update_fields=["is_walk_in", "email"])
        transitioned_at = timezone.now()
        for hook in hooks:
            hook(locked, transitioned_at)
        _end_staff_roles(actor, locked)

        blacklist_outstanding_tokens(locked)
        if credential_writer is not None:
            credential_writer(locked)

        # Decision 308: the new account gets a username with the upgrade; a chosen one is validated
        # here (a refusal rolls the whole transition back), otherwise the best suggestion.
        from apps.makerspaces.public_profile_handles import claim_for_signup
        claim_for_signup(locked, handle)
        audit.record(actor, "member.walk_in_transitioned", target=locked)
        return locked
