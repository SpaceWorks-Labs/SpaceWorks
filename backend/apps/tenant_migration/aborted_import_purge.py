"""What the purge of a space needs when that space is an aborted import (decision 2305).

The space never opened here, so there is no archive step and no waiting period. The people the import
created go with it, unless anything else on this server still points at them.
"""

from django.core.exceptions import ValidationError
from django.db import connection
from django.utils.translation import gettext

from apps.accounts.models import User

from .models_import_job import ImportIdentityDecision, TenantImportJob
from .models_import_objects import TenantImportObject
from .models_protocol import MigrationReceipt

RUNNING = (TenantImportJob.Status.MATERIALIZING, TenantImportJob.Status.FINALIZING)
# Rows the import itself writes for a person it creates, and the write fence the purge may add.
OWN_ROWS = frozenset({"accounts.UserMFA", "accounts.WebAuthnCredential", "encryption.PiiAccountWriteFence"})
# accounts_guard_context deletes a merged shell only while this names the space being purged.
PEOPLE_PURGE_GUC = "app.import_people_purge_makerspace_id"
BATCH = 500


def require_signed_abort(space):
    """Only the signed abort receipt ends a move for good; until then the old server could still cut over."""
    jobs = list(TenantImportJob.objects.select_for_update().filter(target_makerspace=space).order_by("pk"))
    signed = set(MigrationReceipt.objects.filter(
        migration_id__in=[job.pk for job in jobs], operation=MigrationReceipt.Operation.TARGET_ABORT,
        issued_here=True).values_list("migration_id", flat=True))
    if not jobs or any(job.status in RUNNING or job.pk not in signed for job in jobs):
        raise ValidationError(gettext(
            "The move of this space has not ended, so the old server could still switch over to it. "
            "Stop the import for good first."), code="import_not_aborted")


def import_object_keys(space):
    """(private keys, public keys) of the import's files that its own rollback has not confirmed as deleted."""
    private, public = set(), set()
    rows = TenantImportObject.objects.filter(job__target_makerspace=space).exclude(
        state=TenantImportObject.State.ROLLED_BACK)
    for kind, staging, target in rows.values_list("bucket_kind", "staging_key", "target_key").iterator():
        private.add(staging)
        (public if kind == TenantImportObject.BucketKind.PUBLIC_IMAGE else private).add(target)
    return private, public


def lock_imported_people(space):
    """Accounts the import created. An account it only linked existed before and is never in this list."""
    created = ImportIdentityDecision.objects.filter(
        job__target_makerspace=space, target_user__isnull=False,
        identity_resolution=ImportIdentityDecision.IdentityResolution.CREATE_WALK_IN)
    return tuple(User._base_manager.select_for_update().filter(
        pk__in=created.values("target_user_id")).order_by("pk").values_list("pk", flat=True))


def delete_imported_people(ids, makerspace_id):
    """Delete those of `ids` without any other tie. The space's own rows must be gone already."""
    going = _without_ties(set(ids))
    with connection.cursor() as cursor:
        cursor.execute("SELECT set_config(%s, %s, true)", [PEOPLE_PURGE_GUC, str(makerspace_id)])
    people = User._base_manager.filter(pk__in=going)
    people.filter(merged_into__isnull=False).delete()  # merged_into is PROTECT: shells before their person
    people.delete()
    with connection.cursor() as cursor:
        cursor.execute("SELECT set_config(%s, '', true)", [PEOPLE_PURGE_GUC])
    return len(going)


def _without_ties(ids):
    """Any row that still points at the account is a tie, and so are a sign-in and a platform role."""
    accounts = User._base_manager.filter(pk__in=ids)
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
