"""Which stored files a row still names, asked right before a purge deletes one (servability-r2 F1).

Two spaces can name the same file: an import keeps the keys of its source, so an aborted copy and the
import that replaced it once shared them. The rows of the purged space are gone when this is asked, so
every row found here belongs to somebody else.
"""

from django.apps import apps
from django.conf import settings

from apps.backup.capture_managers import every_row
from apps.tenant_rls.context import current

PRIVATE, PUBLIC, FROM_ROW = "private", "public_image", "from_row"
# Coordination rows that hold the only copy of a person's own file.
ACCOUNT_FILES = frozenset({
    ("makerspaces.AccountProfile", "avatar_key"), ("makerspaces.AccountProject", "image_key"),
    ("makerspaces.ProjectImage", "image_key"), ("accounts.AccountProfilePhoto", "object_key"),
})
# Restore copies outlive their space with an empty link, and nobody else ever uses their keys.
NOT_LIVING = frozenset({"backup.RestoreRollbackObject"})
BATCH = 500


class ObjectUseUnknown(RuntimeError):
    """The rows of some spaces are hidden here, so nobody can say that a file is free."""


def _fields():
    """(model label, field, bucket) of everything that can name a living file."""
    from apps.backup.object_ownership_registry import FIELD_OBJECT_RULES, ReferencePolicy

    for rule in FIELD_OBJECT_RULES:
        if rule.model_label not in NOT_LIVING and (
                rule.policy == ReferencePolicy.CANONICAL or (rule.model_label, rule.field_name) in ACCOUNT_FILES):
            yield rule.model_label, rule.field_name, str(rule.bucket)
    yield "tenant_migration.TenantImportObject", "target_key", FROM_ROW
    yield "tenant_migration.TenantImportObject", "staging_key", FROM_ROW


def _open_imports(rows):
    """Once an import is finished the rows of its space name what it uses, and a rolled back file is gone. Nothing ever
    clears those lists, so they would keep a file for good. A job that cannot be seen still holds its files."""
    finished = every_row(apps.get_model("tenant_migration.TenantImportJob")).filter(status="completed")
    return rows.exclude(state="rolled_back").exclude(job__in=finished.order_by().values("pk"))


def named_query(kind, keys):
    """One query over all those fields: the keys of ``keys`` that a row names in this bucket."""
    parts = []
    for label, field, bucket in _fields():
        if bucket not in (kind, FROM_ROW):
            continue
        try:
            model = apps.get_model(label)
        except LookupError:
            continue  # the app is left out of this deployment
        rows = every_row(model).filter(**{f"{field}__in": keys})
        if bucket == FROM_ROW:
            rows = _open_imports(rows)
        if field != "staging_key" and bucket == FROM_ROW:
            rows = rows.filter(bucket_kind=kind)
        elif field == "staging_key" and kind != PRIVATE:
            continue  # an import stages in the private bucket, whatever the file becomes
        parts.append(rows.order_by().values_list(field, flat=True))
    return parts[0].union(*parts[1:])


def _living(bucket, key):
    """The (bucket kind, key) pairs whose row keeps this object: its own, or the final file of a staged one."""
    kinds = [kind for kind, name in ((PRIVATE, settings.AWS_STORAGE_BUCKET_NAME), (PUBLIC, settings.PUBLIC_IMAGE_BUCKET))
             if name == bucket] or [PRIVATE, PUBLIC]  # a renamed bucket: look in both rather than delete
    pairs = {(kind, key) for kind in kinds}
    if key.startswith("staging/public-images/"):
        pairs.add((PUBLIC, key.removeprefix("staging/public-images/")))
    elif key.startswith("staging/"):
        pairs |= {(kind, key.removeprefix("staging/")) for kind in kinds}
    return pairs


def held_objects(objects):
    """Those of the (bucket, key) pairs that a row still names, so they must not be deleted.

    A deleted file never comes back, so the rows of every space are asked, whatever space the caller is
    bound to. Raises `ObjectUseUnknown` when they cannot all be seen: never read that as "free".
    """
    from apps.events.profile_photos.purge_scope import purge_dependency_scope

    living = {pair: _living(*pair) for pair in objects}
    named = set()
    with purge_dependency_scope():
        binding = current()
        if binding is not None and not binding.capability:
            raise ObjectUseUnknown("The rows of all spaces are not visible, so no file is deleted.")
        for kind in (PRIVATE, PUBLIC):
            keys = sorted({key for pairs in living.values() for own, key in pairs if own == kind})
            for start in range(0, len(keys), BATCH):
                named |= {(kind, key) for key in named_query(kind, keys[start:start + BATCH])}
    return {pair for pair, pairs in living.items() if pairs & named}
