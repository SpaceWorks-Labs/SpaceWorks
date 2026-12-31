"""The account-merge engine: one atomic transaction per (survivor, source) pair (#65; U-C).

Only a PROVED intent merges (``account_merge_proofs``). Under the locks (Makerspaces
ascending -> the source's staff invitations -> both accounts by ascending id -> reset envelopes) the engine re-checks every refusal and
the preview digest, revokes every source credential, then walks ``merge_registry`` row by
row: REPOINT moves, KEEP_ON_SHELL stays, UNIQUE_RESOLVE moves unless the survivor holds
the slot (the loser stays on the shell, revoked). Emailed codes alone never move staff
authority from an account with a second factor (``account_merge_authority``). The source becomes an inert shell
(``staff_retirement.shell_values`` with a ``merged-<uuid>`` username, ``merged_into`` the
survivor) under the unification GUC, and one immutable ``AccountMergeRecord(merged)``
keeps its original identity as ciphertext. Old audit rows are untouched (their row MAC
covers ``actor_id``, which never changes). The source's factor never moves (Q3); when the
survivor becomes staff with no factor, the 3-day staff-MFA grace opens (#128 C-1).
"""

from django.utils.translation import gettext
import uuid

from django.conf import settings
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.db.models import Q
from django.utils import timezone

from apps.core.lock_order import enter_pii_fence, lock_makerspace_rows
from apps.accounts import account_merge_authority as authority, account_merge_walk as walk
from apps.accounts.account_merge_eligibility import (
    MERGE_NOT_ALLOWED, PREVIEW_STALE, PROOF_EXPIRED, TENANT_GATED, MergeRefused, require_survivor,
    source_email, source_refusal,
)
from apps.accounts.account_merge_shell import open_grace, record, shell
from apps.accounts.models_account_merge import AccountMergeIntent as Intent

_REFUSAL_TEXT = {"already_merged": "That account is already linked.",
                 MERGE_NOT_ALLOWED: "These accounts cannot be linked."}


def confirm(request, intent_id, preview_sha256):
    from apps.accounts import reauthentication
    from apps.accounts.staff_identity import has_elevated_authority, require_staff_mfa

    survivor = request.user
    require_survivor(survivor)
    reauthentication.require_recent_reauth(request)
    if has_elevated_authority(survivor):
        require_staff_mfa(survivor, getattr(request, "auth", None))
    try:
        walk.assert_classified()
    except walk.UnclassifiedReference:
        raise MergeRefused(MERGE_NOT_ALLOWED, gettext("Linking accounts is unavailable on this server.")) from None
    key = _snapshot_key(survivor)
    result, addresses = _merge(survivor.pk, intent_id, preview_sha256, key)
    from apps.accounts.account_merge_mail import send_linked
    transaction.on_commit(lambda: send_linked(addresses, survivor.pk))
    return result


def _snapshot_key(survivor):
    """The survivor's per-account key, prepared outside the transaction, or ``None``
    (deployment key) when account keys are not configured on this server."""
    if not getattr(settings, "ACCOUNT_SAVED_DETAILS_ENABLED", False):
        return None
    from apps.encryption.account_readiness import SavedDetailsUnavailable
    from apps.encryption.account_services import prepare_account_key

    try:
        return prepare_account_key(survivor.pk)
    except RuntimeError as exc:
        raise SavedDetailsUnavailable() from exc


def _spaces(*user_ids):
    from apps.backup.capture_managers import every_row
    from apps.accounts.account_deletion_discovery import _model
    from apps.makerspaces.models import Makerspace, MakerspaceMembership

    ids = set(every_row(MakerspaceMembership).filter(
        Q(user_id__in=user_ids) | Q(activated_by_id__in=user_ids) | Q(revoked_by_id__in=user_ids)
        | Q(verified_by_id__in=user_ids) | Q(witnessed_by_id__in=user_ids),
    ).values_list("makerspace_id", flat=True))
    ids.update(Makerspace.objects.filter(Q(created_by_id__in=user_ids) | Q(archived_by_id__in=user_ids))
               .values_list("pk", flat=True))
    feed = _model("bookings.BookingCalendarFeed")
    if feed is not None:
        ids.update(every_row(feed).filter(user_id__in=user_ids).values_list("makerspace_id", flat=True))
    return sorted(ids - {None})


def _lock_spaces(ids):
    from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
    from apps.tenant_migration.gate_runtime import assert_write_allowed

    for pk in ids:
        try:
            assert_write_allowed(pk)
        except SourceMigrationGateClosed:
            raise MergeRefused(TENANT_GATED, gettext("A makerspace of one account is temporarily unavailable.")) from None
    enter_pii_fence(ids)
    list(lock_makerspace_rows(ids, role="write").order_by("pk"))


@transaction.atomic
def _merge(survivor_id, intent_id, preview_sha256, key):
    from apps.accounts.account_merge_preview import build
    from apps.accounts.account_merge_proofs import locked_intent
    from apps.accounts.credential_locks import lock_credentials
    from apps.accounts.credential_revocation import revoke_all_credentials
    from apps.accounts.models import PasswordResetEnvelope, User

    survivor = User.objects.get(pk=survivor_id)
    intent = locked_intent(survivor, intent_id)
    now = timezone.now()
    if intent.state != Intent.State.PROVED or now >= intent.expires_at or intent.source is None:
        raise MergeRefused(PROOF_EXPIRED, gettext("Prove the other account again."))
    source = intent.source
    spaces = _spaces(survivor.pk, source.pk)
    _lock_spaces(spaces)
    source = lock_credentials(source, extra_user_ids=(survivor.pk,))
    survivor = User.objects.get(pk=survivor.pk)  # the shared credential lock already holds both rows
    require_survivor(survivor)
    _refuse(source_refusal(source, survivor))
    if intent.method == Intent.Method.CREDENTIALS and authority.new_factor(source):
        _refuse(MERGE_NOT_ALLOWED)  # an alert arrived since the proof
    if set(_spaces(survivor.pk, source.pk)) != set(spaces):
        raise MergeRefused(PREVIEW_STALE, gettext("The accounts changed. Review the preview again."))
    # Rebuild the approved preview under both account locks. Credential revocation
    # changes some of its row counts, so verify the full digest before revoking.
    withheld = authority.withheld(intent, source)  # before revoking: revocation may drop the factor
    approved = build(survivor, source, withheld=withheld)
    if not preview_sha256 or approved["preview_sha256"] != preview_sha256:
        raise MergeRefused(PREVIEW_STALE, gettext("The accounts changed. Review the preview again."))
    revoke_all_credentials(source, reason="account_merge", actor=survivor)
    list(PasswordResetEnvelope.objects.select_for_update().filter(
        user_id__in=[survivor.pk, source.pk]).order_by("user_id", "pk"))
    from apps.payments.models import Payment
    charges = approved["pending_charge_cancellations"]
    if charges:
        list(Payment.objects.select_for_update().filter(pk__in=[charge["id"] for charge in charges]).order_by("pk"))
    preview = build(survivor, source, withheld=withheld)
    if preview["pending_charge_cancellations"] != charges:
        raise MergeRefused(PREVIEW_STALE, gettext("The accounts changed. Review the preview again."))
    addresses = [survivor.email, source_email(source)]
    run_id = uuid.uuid4()
    with connection.cursor() as cursor:
        cursor.execute("SELECT set_config('app.account_unification_run_id', %s, true)", [str(run_id)])
    from apps.makerspaces.account_profile_account_merge import merge_profiles
    merge_profiles(source.pk, survivor.pk)  # two profiles for one person: combine content (decision 305)
    candidates = authority.movable_rows(source.pk)
    counts = _walk(source.pk, survivor, now, withheld=withheld)
    merged = record(survivor, source, intent, run_id, preview, counts, key, now)
    shell(source, survivor, now)
    with connection.cursor() as cursor:
        cursor.execute("SELECT set_config('app.account_unification_run_id', '', true)")
    _prove_constraints()
    grace = open_grace(survivor, preview, now)
    intent.state, intent.consumed_at = Intent.State.CONSUMED, now
    intent.save(update_fields=["state", "consumed_at"])
    gained = sorted({slug for row in preview["privilege_diff"]["roles_gained"] for slug in row["roles"]})
    from apps.audit import services as audit
    audit.record(survivor, "account.merged", target=survivor, meta={
        "proof_method": intent.method, "source_id": source.pk, "record_id": str(merged.pk),
        "counts": counts, "roles_gained": gained, "authority_withheld": withheld, "grace_opened": grace})
    authority.record_moves(survivor, source.pk, str(merged.pk), candidates)
    return {"merged": True, "record_id": merged.pk, "roles_gained": preview["privilege_diff"]["roles_gained"],
            "grace_opened": grace, "counts": counts}, addresses


def _refuse(refusal):
    if refusal is not None:
        raise MergeRefused(refusal, _REFUSAL_TEXT.get(refusal, _REFUSAL_TEXT[MERGE_NOT_ALLOWED]))


def _prove_constraints():
    """Fire the deferred membership/account triggers now, as a typed refusal."""
    try:
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
            cursor.execute("SET CONSTRAINTS ALL DEFERRED")
    except IntegrityError:
        raise MergeRefused(MERGE_NOT_ALLOWED, gettext("These accounts cannot be linked automatically.")) from None


def _walk(source_id, survivor, now, *, withheld=False):
    """Move what may move. A row the database will not let move (a unique slot, or a guard
    on a row the registry calls mutable) stays on the shell, where ``actor_ids_for`` still
    reads it as the person's; only UNIQUE_RESOLVE losers and ``withheld`` authority are revoked."""
    counts = {"repointed": 0, "kept_on_shell": 0, "unique_moved": 0, "unique_kept": 0, "revoked": 0}
    survivor_id = survivor.pk
    from apps.makerspaces.models import Makerspace

    for model, column, disposition in walk.references():
        found = walk.rows(model, column, source_id)
        if disposition == walk.KEEP_ON_SHELL:
            counts["kept_on_shell"] += found.count()
            continue
        if withheld and (kept := list(authority.rows(model, column, source_id).order_by("pk"))):
            found = found.exclude(pk__in=[row.pk for row in kept])
            counts["kept_on_shell"] += len(kept)
            if disposition == walk.UNIQUE_RESOLVE:  # the person's own grant, not a mention of them as its author
                counts["revoked"] += sum(bool(_revoke(model, row, now, survivor)) for row in kept)
        if model is Makerspace:  # name the spaces `_lock_spaces` holds: no other row may be locked after the accounts
            found = found.filter(pk__in=list(found.values_list("pk", flat=True)))
        if disposition == walk.REPOINT:
            updated = _savepoint(lambda: found.update(**{column: survivor_id}))
            if updated is not None:
                counts["repointed"] += updated
                continue
        unique = disposition == walk.UNIQUE_RESOLVE
        for row in list(found.order_by("pk")):
            moved = not walk.conflicts(model, column, row, survivor_id) and _savepoint(
                lambda: walk.rows(model, column, source_id).filter(pk=row.pk).update(**{column: survivor_id}))
            if moved:
                counts["unique_moved" if unique else "repointed"] += 1
                continue
            counts["unique_kept" if unique else "kept_on_shell"] += 1
            if unique and _revoke(model, row, now, survivor):
                counts["revoked"] += 1
    return counts


def _revoke(model, row, now, survivor):
    from apps.makerspaces.models import MakerspaceMembership

    if model is MakerspaceMembership:
        return walk.revoke_loser(model, row, now, actor=survivor)
    return _savepoint(lambda: walk.revoke_loser(model, row, now))


def _savepoint(write):
    """Run ``write`` in a savepoint; ``None`` when the database refused it."""
    try:
        with transaction.atomic():
            return write()
    except DatabaseError:
        return None
