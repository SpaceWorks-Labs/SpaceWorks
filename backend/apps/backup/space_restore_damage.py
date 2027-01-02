"""Files of a backup that cannot be used (decision 2456).

A damaged or missing file does not stop a restore. It counts as missing only when the store does not hold
it intact and a restored record names it; the superadmin then has to accept the number before confirming.
"""

from django.apps import apps
from django.db import models
from django.utils.text import capfirst
from django.utils.translation import gettext

from apps.tenant_migration import object_storage

from .digests import sha256_file
from .object_ownership_registry import FIELD_OBJECT_RULES, ReferencePolicy
from .slice_rows import SLICE_ROW_SPECS
from .space_restore_objects import stored_matches
from .space_restore_org_cards import left_out_files
from .space_restore_plan import KEPT_LIVE, SpaceRestoreError, live_queryset

NAMED = 5


def damaged_files(makerspace, archive, planned):
    """What the preview stores: how many files would be missing, their storage names and which records
    lose them. ``missing`` and ``tolerated`` are (bucket kind, key) pairs the confirm and apply hold to.

    Each file is read in pieces; nothing out of a file is reported.
    """
    bad = _bad_in_archive(archive)
    named = [row for row in _named_by(makerspace, archive, planned) if row[3] in bad] if bad else []
    missing = {file for file in {row[3] for row in named} if not _in_store(*file, bad[file])}
    records = {}
    for label, pk, name, file in named:
        if file in missing:
            records.setdefault(label, {})[pk] = name
    lost = [{"label": label, "name": capfirst(str(apps.get_model(label)._meta.verbose_name_plural)),
             "count": len(rows), "first": [rows[pk] for pk in sorted(rows)[:NAMED]]}
            for label, rows in sorted(records.items())]
    return {"count": len(missing), "names": sorted(key for _kind, key in missing)[:NAMED], "records": lost,
            "missing": sorted(list(file) for file in missing),
            # Skipped by the file copy: what is missing, and bad copies the store or no record makes up for.
            "tolerated": sorted(list(file) for file in bad)}


def _in_store(kind, key, sha256):
    """A file never captured has no recorded hash: whatever the store holds under its name now is it."""
    return object_storage.object_exists(kind, key) if sha256 is None else stored_matches(kind, key, sha256)


def require_accepted(found, accepted):
    """``found`` now must not be missing more than the superadmin accepted from the preview."""
    new = sorted(key for kind, key in found["missing"] if [kind, key] not in accepted)
    if new:
        raise SpaceRestoreError("archive_files_damaged", gettext(
            "More files are damaged or missing than the preview showed (%(count)s, for example %(names)s). "
            "Make a new preview. Nothing was changed."
        ) % {"count": len(new), "names": ", ".join(new[:NAMED])})


def require_still_there(archive, tolerated):
    """Inside the closed space: presence and size only; the contents were hashed just before."""
    skip = {tuple(file) for file in tolerated}
    for item in archive.objects():
        if item.get("retention_state") == "expired" or (item["bucket_kind"], item["key"]) in skip:
            continue
        path = archive.object_path(item)
        size = item.get("size")
        if not path.is_file() or size is not None and path.stat().st_size != int(size):
            if (item["bucket_kind"], item["key"]) not in left_out_files(archive):
                raise SpaceRestoreError("archive_unreadable", gettext(
                    "The unpacked backup changed while it was being restored. Nothing was changed."))


def _bad_in_archive(archive):
    """{(bucket kind, key): recorded hash} of the files the backup should hold and does not, intact."""
    left_out = left_out_files(archive)
    bad = {}
    for item in archive.objects():
        file = (item["bucket_kind"], item["key"])
        if item.get("retention_state") == "expired" or file in left_out:
            continue
        path = archive.object_path(item)
        if not path.is_file() or sha256_file(path) != item["sha256"]:
            bad[file] = item["sha256"]
    for item in archive.not_captured():
        bad[(item["bucket_kind"], item["key"])] = None
    return bad


def _named_by(makerspace, archive, planned):
    """(type, pk, name, file) of every file a record names after the restore."""
    for rule in FIELD_OBJECT_RULES:
        label = rule.model_label
        if label not in SLICE_ROW_SPECS or rule.policy == ReferencePolicy.COORDINATION_ONLY:
            continue
        model = apps.get_model(label)
        if label in KEPT_LIVE:
            rows = ((row[model._meta.pk.attname], row)
                    for row in live_queryset(label, makerspace.pk).values().iterator(chunk_size=500))
        else:
            skipped = planned.skipped.get(label, set())
            rows = ((pk, row["fields"]) for row in archive.rows(label)
                    if (pk := model._meta.pk.to_python(row["pk"])) not in skipped)
        for pk, fields in rows:
            key = fields.get(rule.field_name)
            if isinstance(key, str) and key:
                yield label, str(pk), _record_name(model, pk, fields), (str(rule.bucket_for(fields)), key)


def _record_name(model, pk, fields):
    """A plain name or title; an encrypted or missing one is not shown."""
    for field in model._meta.concrete_fields:
        if field.name in ("name", "title") and type(field) is models.CharField and fields.get(field.attname):
            return str(fields[field.attname])[:80]
    return f"#{pk}"
