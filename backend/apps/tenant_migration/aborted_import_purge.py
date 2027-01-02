"""What the purge of a space needs when that space is an aborted import (decision 2305).

The space never opened here, so there is no archive step and no waiting period. The people the import
created go with it, unless anything else on this server still points at them.
"""

from django.core.exceptions import ValidationError
from django.db import connection
from django.db.models import Q
from django.utils.translation import gettext

from apps.accounts.models import User
from apps.accounts.staff_identity import shell_q

from .models_import_job import ImportIdentityDecision, TenantImportJob
from .models_protocol import MigrationReceipt

RUNNING = (TenantImportJob.Status.MATERIALIZING, TenantImportJob.Status.FINALIZING)
# Rows the import itself writes for a person it creates, and the write fence the purge may add.
OWN_ROWS = frozenset({"accounts.UserMFA", "accounts.WebAuthnCredential", "encryption.PiiAccountWriteFence"})
# accounts_guard_context deletes a merged shell only while this names the space being purged.
PEOPLE_PURGE_GUC = "app.import_people_purge_makerspace_id"
BATCH = 500


def require_signed_abort(space):
    """Only the signed abort receipt ends a move for good; until then the old server could still cut over.

    A hand-carried import that ``offline_stop`` ended needs none. No pairing on this server names it, so no old
    server waits for its answer; one paired later still gets a signed abort, because its number is never reused.
    """
    from .offline_stop import is_hand_carried
    ended = TenantImportJob.Status.ABANDONED
    jobs = list(TenantImportJob.objects.select_for_update().filter(target_makerspace=space).order_by("pk"))
    signed = set(MigrationReceipt.objects.filter(
        migration_id__in=[job.pk for job in jobs], operation=MigrationReceipt.Operation.TARGET_ABORT,
        issued_here=True).values_list("migration_id", flat=True))
    if not jobs or any(
            job.status in RUNNING or (job.pk not in signed and not (job.status == ended and is_hand_carried(job)))
            for job in jobs):
        raise ValidationError(gettext(
            "The move of this space has not ended, so the old server could still switch over to it. "
            "Stop the import for good first."), code="import_not_aborted")


def purge_notice(space):
    """What a superadmin is told before purging this space, or None when it is no aborted import. It never blocks."""
    from apps.makerspaces.lifecycle_purge_money import unsettled_money
    if space.lifecycle_state != space.LifecycleState.ABORTED:
        return None
    return {"unsettled": unsettled_money(space), "people_recorded": not ImportIdentityDecision.objects.filter(
        job__target_makerspace=space, target_user__isnull=True,
        identity_resolution=ImportIdentityDecision.IdentityResolution.CREATE_WALK_IN).exists()}


def notice_lines(space):
    """The same as sentences, for the Django admin."""
    from apps.makerspaces.lifecycle_purge_money import amounts_text
    notice = purge_notice(space)
    if notice is None:
        return []
    lines = [gettext("People who came only with this import are deleted too.") if notice["people_recorded"] else
             gettext("This import has no record of the people it created, so they stay.")]
    if any(notice["unsettled"].values()):
        lines.append(gettext("Unsettled money in this copy: %(amounts)s.") % {
            "amounts": amounts_text(notice["unsettled"])})
        lines.append(gettext("This money is settled on the old server. Make sure that server has the space back "
                             "before you delete this copy."))
    return lines


def lock_imported_people(space, actor):
    """Accounts the import created. An account it only linked existed before and is never in this list.

    The acting account is locked in the same pass, so all account rows are taken in one PK order.
    """
    created = ImportIdentityDecision.objects.filter(
        job__target_makerspace=space, target_user__isnull=False,
        identity_resolution=ImportIdentityDecision.IdentityResolution.CREATE_WALK_IN).values("target_user_id")
    locked = list(User._base_manager.select_for_update().filter(
        Q(pk__in=created) | Q(pk=actor.pk)).order_by("pk").values_list("pk", flat=True))
    people = set(created.values_list("target_user_id", flat=True))
    return tuple(pk for pk in locked if pk in people)


def delete_imported_people(ids, makerspace_id):
    """Delete those of `ids` without any other tie -> the ids deleted. The space's own rows must be gone already."""
    going = _without_ties(set(ids))
    with connection.cursor() as cursor:
        cursor.execute("SELECT set_config(%s, %s, true)", [PEOPLE_PURGE_GUC, str(makerspace_id)])
    people = User._base_manager.filter(pk__in=going)
    people.filter(merged_into__isnull=False).delete()  # merged_into is PROTECT: shells before their person
    people.delete()
    with connection.cursor() as cursor:
        cursor.execute("SELECT set_config(%s, '', true)", [PEOPLE_PURGE_GUC])
    return sorted(going)


def _unchanged_here():
    """Accounts nobody signed up, verified or restricted on this server.

    No import writes the four identity facts, so one that is set was set here. A restriction must outlive the
    copy, or the person could register again without it. Shells and stubs are always stored as suspended.
    """
    unrestricted = Q(access_status=User.AccessStatus.ACTIVE) | shell_q() | Q(is_tenant_dump_stub=True)
    return unrestricted & Q(email_verified_at__isnull=True, phone_verified_at__isnull=True,
                            self_registered_at__isnull=True, telegram_user_id="")


def _without_ties(ids):
    """Any row that still points at the account is a tie, and so is a platform role or a change made here.

    A member's sign-in does not write `last_login`: its audit row is what points at them.
    """
    accounts = User._base_manager.filter(_unchanged_here(), pk__in=ids)
    ids = set(accounts.filter(
        last_login__isnull=True, is_staff=False, is_superuser=False, role=User.Role.REQUESTER,
    ).values_list("pk", flat=True))
    for relation in User._meta.get_fields(include_hidden=True):
        if not relation.auto_created or relation.concrete or relation.many_to_many:
            continue  # the hidden through table of a many-to-many has a relation of its own
        model, column = relation.related_model, relation.field.attname
        if model is User or model._meta.label in OWN_ROWS:
            continue
        ordered = sorted(ids)
        for start in range(0, len(ordered), BATCH):
            ids.difference_update(model._base_manager.filter(
                **{f"{column}__in": ordered[start:start + BATCH]}).values_list(column, flat=True))
    # A person whose merged account has to stay, stays as well.
    ids.difference_update(User._base_manager.filter(merged_into_id__in=ids).exclude(
        pk__in=ids).values_list("merged_into_id", flat=True))
    return ids
