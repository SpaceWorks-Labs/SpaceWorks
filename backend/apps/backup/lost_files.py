"""Files a record names that the store no longer has (decision 2459 corrected, and 2460).

Every backup goes on without a file that is PROVEN gone: the store answered "no such object" for the final
key, the staging key and the final key again. The manifest lists it under ``storage.not_captured`` and the
backup counts as complete with files missing. A store that cannot be reached, a refused login, a wrong hash
or an unreadable file still fails the backup, and so does a loss too large to be a real one.

A record whose upload was never finished has lost nothing: it is listed as ``storage.never_uploaded``,
not counted and not warned about. A file that no record expects any more is listed as ``storage.not_expected``.

Read the numbers with ``files_missing`` and ``files_total``; nothing else should know the manifest's shape.
"""

import logging

from django.apps import apps
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_noop

from apps.backup import pending_uploads, storage
from apps.backup.build_errors import BackupBuildError

logger = logging.getLogger(__name__)
NOT_CAPTURED = "not_captured"
#: Below this many files in a bucket the limit does not apply, if the bucket itself answers.
LIMIT_FROM = 10
MOSTLY_GONE = gettext_noop(
    "The backup found that all or most files are not in the storage. This usually means a wrong bucket or "
    "wrong storage credentials. Check the storage settings and try again. Nothing was changed.")
#: Upload-first records: the row exists before its file, and this says it never arrived. Only states before
#: arrival belong here (F66): an uploaded, unprocessed or refused file is a file, and losing it is a loss.
UNFINISHED = {
    "evidence.EvidencePhoto": Q(consumption_state="unconsumed"),
    "machines.ServiceRequestFile": Q(attached_at__isnull=True),
    "events.StageFormAsset": Q(state="initiated"),
    "payments.FinanceAttachment": Q(state="initiated"),
    "events.SubmissionAsset": Q(state__in=("reserved", "uploading")),
    "events.HackathonParticipantAsset": Q(state__in=("reserved", "uploading")),
    "accounts.MemberSavedAsset": Q(state="uploading"),
    "card_designs.CardDesignAsset": Q(ready=False),
    "data_export.DataExportJob": ~Q(status="available"),
}
#: The record itself says its file was removed on purpose. Such a record moves without one.
REMOVED = {
    "events.StageFormAsset": Q(state__in=("expired", "deleted")),
    "payments.FinanceAttachment": Q(state__in=("expired", "deleted")),
    "events.SubmissionAsset": Q(state__in=("aborted", "deleted")) | Q(deleted_at__isnull=False),
    "events.HackathonParticipantAsset": Q(state__in=("aborted", "deleted")) | Q(deleted_at__isnull=False),
    "accounts.MemberSavedAsset": Q(state="deleted"),
}


def uploads_still_checked(manifest):
    """Uploads that were still being checked when it was made: not in it, and not a loss (decision 2468)."""
    return (manifest or {}).get("storage", {}).get("uploads_still_checked", 0)


def files_missing(manifest):
    """How many files this backup does not hold because the store no longer had them."""
    return len((manifest or {}).get("storage", {}).get(NOT_CAPTURED, ()))


def files_total(manifest):
    """How many files the records of this backup name and finished uploading, held or missing."""
    return sum((manifest or {}).get("storage", {}).get("held_by_bucket", {}).values()) + files_missing(manifest)


def capture_what_is_there(root, object_keys, modes, capture, lost):
    """``capture_objects`` file by file into ``root``; those the store does not have are added to ``lost``."""
    manifest = []
    for kind, files in object_keys.items():
        for key, facts in sorted(files.items()):
            try:
                manifest += capture(root, {kind: {key: facts}}, modes)
            except storage.BackupObjectMissing:
                lost.append({"bucket_kind": kind, "key": key, "reason": "not in the store"})
    return manifest


def account(archive, manifest, absent, missing_pictures=()):
    """The ``storage`` facts about what is missing, from the records as they are NOW.

    Call outside the snapshot's transaction: a file its owner or retention removed during the run is no loss.
    Raises ``BackupBuildError`` when a bucket lost too much for it to be real.
    """
    lost, never, unexpected = [], [], []
    for item in absent:
        state = _what_names(item["bucket_kind"], item["key"])
        if state == "finished":
            lost.append(item)
        elif state == "unfinished":
            never.append({**item, "reason": "never uploaded"})
        else:
            unexpected.append({**item, "reason": "no record expects it"})
    gone = [*lost, *missing_pictures]
    # A picture a record still names is lost like any other file (a changed one is named by nobody by now).
    # An older project row keeps naming a picture its owner removed; the account's row decides.
    lost += [item for item in missing_pictures
             if _what_names(item["bucket_kind"], item["key"], but=("makerspaces.MemberProject",)) == "finished"]
    held = {}
    for item in manifest:
        if item.get("retention_state") != "expired":
            held[item["bucket_kind"]] = held.get(item["bucket_kind"], 0) + 1
    _refuse_if_mostly_gone(held, gone)
    if gone:
        logger.warning("backup_files_not_in_store", extra={"total": len(gone)})
    facts = {"held_by_bucket": held}
    if lost:
        facts[NOT_CAPTURED] = lost
    if never:
        facts["never_uploaded"] = never
    if unexpected:
        facts["not_expected"] = unexpected
    space = archive.makerspace_id if archive.scope == "makerspace" else None
    if waiting := pending_uploads.count(space):
        facts["uploads_still_checked"] = waiting  # not in the backup, and not a loss (decision 2468)
    all_gone = sorted({item["bucket_kind"] for item in lost} - set(held))
    before = _held_before(archive)
    if all_gone := [kind for kind in all_gone if before.get(kind)]:
        facts["all_gone_buckets"] = all_gone  # a wrong but reachable bucket looks like this
    return facts


def _refuse_if_mostly_gone(held, gone):
    """Per bucket: from ``LIMIT_FROM`` files, more than half gone and at least that many (or all) fails."""
    for kind in {item["bucket_kind"] for item in gone}:
        lost = sum(1 for item in gone if item["bucket_kind"] == kind)
        total = lost + held.get(kind, 0)
        if total < LIMIT_FROM:
            storage.require_bucket(kind)  # the store must answer for it before a loss is believed
        elif lost >= LIMIT_FROM and lost * 2 > total:
            raise BackupBuildError(MOSTLY_GONE)


def expects_no_file(kind, key):
    """Every record naming this file says it never arrived or was removed. In doubt: a file is expected."""
    named = False
    for model, rows in _naming(kind, key):
        label = model._meta.label
        for row in rows.values("pk"):
            named = True
            quiet = [rules[label] for rules in (UNFINISHED, REMOVED) if label in rules]
            if not any(rows.filter(condition, pk=row["pk"]).exists() for condition in quiet):
                return False
    return named


def _naming(kind, key):
    """``(model, rows naming the file)`` for every column that can name one."""
    from apps.backup.object_ownership_registry import FIELD_OBJECT_RULES, ReferencePolicy

    for rule in FIELD_OBJECT_RULES:
        if rule.policy == ReferencePolicy.COORDINATION_ONLY or rule.bucket.value not in (kind, "from_row"):
            continue
        model = apps.get_model(rule.model_label)
        rows = model._base_manager.filter(**{rule.field_name: key})
        if rule.bucket.value == "from_row":
            rows = rows.filter(**rule.bucket_filter(kind))
        yield model, rows


def _what_names(kind, key, *, but=()):
    """``"finished"``, ``"unfinished"`` or ``""`` (no record expects this file any more)."""
    from apps.backup.build_errors import BackupBuildError as Refused
    from apps.backup.object_ownership_registry import FIELD_OBJECT_RULES
    from apps.backup.object_reference_retention import adapter_for

    answer, now = "", timezone.now()
    rules = {rule.model_label: rule for rule in FIELD_OBJECT_RULES if rule.retention_aware}
    for model, rows in _naming(kind, key):
        label = model._meta.label
        if label in but:
            continue
        rule = rules.get(label)
        adapter = adapter_for(rule) if rule else None
        unfinished = UNFINISHED.get(label)
        for row in rows.values("pk", *(adapter.query_fields if adapter else ())):
            if unfinished is not None and rows.filter(unfinished, pk=row["pk"]).exists():
                answer = "unfinished"
                continue
            if adapter:
                try:
                    facts = adapter.project(row, now)
                except Refused:
                    continue  # being cleaned up
                if not facts.capture or facts.retention_state == "expired":
                    continue
            return "finished"
    return answer


def _held_before(archive):
    """{bucket kind: files held} of the last good backup of the same space or server."""
    from apps.backup.models import BackupArchive

    previous = BackupArchive.objects.filter(
        scope=archive.scope, makerspace_id=archive.makerspace_id, status=BackupArchive.Status.AVAILABLE,
    ).exclude(pk=archive.pk).exclude(trigger=BackupArchive.Trigger.EXTRACTED).order_by("-completed_at").first()
    return (previous.manifest.get("storage", {}).get("held_by_bucket", {})) if previous else {}
