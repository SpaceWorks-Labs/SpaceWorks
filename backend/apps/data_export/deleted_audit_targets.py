"""Prove which dangling EvidencePhoto audit targets were cleaned abandoned uploads.

Old ``evidence.upload_url_issued``/``evidence.viewed`` rows keep naming a photo that
abandoned-upload cleanup later deleted. Such a target becomes inert source provenance
ONLY when an immutable same-tenant ``evidence.abandoned_upload_deleted`` audit names
that exact ID. Any other missing EvidencePhoto target fails closed, as before.
"""

from collections import defaultdict

from django.apps import apps
from django.core.exceptions import ValidationError

from apps.backup.capture_managers import every_row

from .errors import ExportIntegrityError

EVIDENCE_TARGET_TYPE = "evidence.evidencephoto"
DESTINATION_TARGET_TYPE = "integrations.notificationdestination"
CLEANUP_ACTION = "evidence.abandoned_upload_deleted"


def unavailable_audit_targets(makerspace_id, rows, target_for):
    """Find generic target pairs that the scoped portable dataset cannot carry."""
    from apps.tenant_migration.archive_stream import PORTABLE_DATASETS
    from apps.tenant_migration.audit_references import AuditReferenceDisposition

    pending = defaultdict(set)
    for row in rows:
        target = target_for(row.target_type)
        if not row.target_id or target.disposition is not AuditReferenceDisposition.REMAP:
            continue
        label = target.target_model_label
        if label not in {"evidence.EvidencePhoto", "integrations.NotificationDestination"}:
            pending[label].add(str(row.target_id))
    unavailable = set()
    for label, keys in pending.items():
        model = apps.get_model(label)
        dataset = PORTABLE_DATASETS[label]
        pks = [model._meta.pk.to_python(key) for key in keys]
        scoped = every_row(model).filter(dataset.predicate.as_q(makerspace_id), pk__in=pks)
        found = {str(pk) for pk in scoped.values_list("pk", flat=True)}
        unavailable.update((label, key) for key in keys - found)
    return unavailable


def unavailable_audit_meta_ids(makerspace_id, candidates):
    """Resolve only against what each PORTABLE dataset can actually carry."""
    from apps.tenant_migration.archive_stream import PORTABLE_DATASETS

    missing = set()
    for label, ids in candidates.items():
        model = apps.get_model(label)
        scope = PORTABLE_DATASETS[label].predicate.as_q(makerspace_id)
        keys = {}
        for value in ids:
            try:
                keys[value] = model._meta.pk.to_python(value)
            except (ValidationError, ValueError, TypeError):
                missing.add((label, value))
        entries = list(keys.items())
        for start in range(0, len(entries), 500):
            batch = entries[start:start + 500]
            found = {str(pk) for pk in every_row(model).filter(
                scope, pk__in=[pk for _, pk in batch],
            ).values_list("pk", flat=True)}
            missing.update((label, value) for value, pk in batch if str(pk) not in found)
    return missing


def deleted_destination_targets(makerspace_id, rows):
    """A removed notification destination can survive only as inert audit history."""
    wanted = {str(row.target_id) for row in rows
              if row.target_id and str(row.target_type).lower() == DESTINATION_TARGET_TYPE}
    if not wanted:
        return set()
    try:
        model = apps.get_model("integrations", "NotificationDestination")
    except LookupError:
        return set()
    present = every_row(model).filter(
        makerspace_id=makerspace_id, pk__in=[model._meta.pk.to_python(value) for value in wanted],
    ).values_list("pk", flat=True)
    return wanted - {str(value) for value in present}


def cleaned_evidence_targets(makerspace_id, rows):
    """Return the set of target_id strings that are proven-cleaned for these rows."""
    wanted = {
        str(row.target_id)
        for row in rows
        if row.target_id and str(row.target_type).lower() == EVIDENCE_TARGET_TYPE
    }
    if not wanted:
        return set()
    EvidencePhoto = apps.get_model("evidence", "EvidencePhoto")
    AuditLog = apps.get_model("audit", "AuditLog")
    numeric = {value for value in wanted if value.isdigit()}
    present = {
        str(pk)
        for pk in EvidencePhoto.objects.filter(
            makerspace_id=makerspace_id, pk__in=[int(value) for value in numeric]
        ).values_list("pk", flat=True)
    }
    missing = wanted - present
    if not missing:
        return set()
    proven = {
        str(value)
        for value in AuditLog.objects.filter(
            makerspace_id=makerspace_id,
            action=CLEANUP_ACTION,
            meta__evidence_id__in=[int(value) for value in missing if value.isdigit()],
        ).values_list("meta__evidence_id", flat=True)
    }
    unproven = missing - proven
    if unproven:
        raise ExportIntegrityError(
            "AuditLog targets missing EvidencePhoto rows without a cleanup record: "
            f"{sorted(unproven)[:5]}."
        )
    return proven
