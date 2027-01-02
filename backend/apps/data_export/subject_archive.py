"""Bounded JSON/ZIP projection using the existing export field dispositions."""

import json
import tempfile
import time
import zipfile
from dataclasses import replace
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, transaction
from django.utils import timezone

from apps.accounts.address_ownership import OwnAddresses
from apps.accounts.staff_identity import actor_ids_for
from config.locale_resolution import override_for

from . import REGISTRY_VERSION
from .archive import source_value, transform_value
from .datasets import DATASETS
from .fields import EXTERNAL_REFERENCES
from .runner import ExportDeadlineExceeded
from .subject_left_out import left_out_report
from .subject_people_roles import allowed_columns, person_or_role
from .subject_person_paths import own_rows, own_value
from .subject_private_columns import hidden_columns
from .subject_selectors import subject_query
from .types import Fidelity, Redacted


# Card columns that are the organiser's private note or an internal key, not the holder's data.
HOLDER_PRIVATE = {
    "id_programmes.IdProgrammeCard": {"status_reason", "email_digest", "invite_digest", "photo_object_key"},
    "events.EventIdCard": {"revoked_reason", "revoked_by", "photo_object_key"},
}


# The person's own account dates and choices. No tenant dataset may carry them, so they are added here.
ACCOUNT_DATES = ("last_login", "email_verified_at", "phone_verified_at", "self_registered_at", "optional_notice_events",
                 "telegram_user_id", "is_walk_in", "deletion_requested_at", "deletion_purge_after", "account_restored_at")


def project_subject_row(dataset, row, subject_id, *, subject_ids=None):
    if subject_ids is None:
        subject_ids = {subject_id}
    result = {}
    hidden = hidden_columns(dataset.model, row, subject_ids)
    allowed = allowed_columns(dataset.model, row, subject_ids)
    for column in dataset.columns:
        source = column.sources[0]
        if source in hidden or (allowed is not None and source not in allowed):
            continue
        if dataset.model == "makerspaces.GuestPass" and source == "issuing_intent":
            continue
        if dataset.model in {"events.EventLoanContext", "bookings.BookingLoanContext"} and source in {"event", "participant_registration", "booking", "revision"}:
            continue
        if dataset.model == "events.EventBookingDecision" and source in {"event", "booking", "intent", "operation_id", "generation", "revision"}:
            continue
        if source in HOLDER_PRIVATE.get(dataset.model, ()):
            continue
        if "__" in source:
            # Derived other-actor names never enter a subject's global-user closure.
            continue
        value = source_value(row, source)
        model_field = row._meta.get_field(source)
        value = person_or_role(dataset.model, row, model_field, value, subject_ids)
        if source.endswith("_actor_snapshot"):
            value = None
        if (dataset.model, source) in EXTERNAL_REFERENCES:
            # A cross-space routing reference is outside this subject's tenant.
            result[column.name] = None
            continue
        disposition = column.disposition
        if dataset.model == "audit.AuditLog":
            if source == "meta":
                disposition = Redacted("meta_redacted")
            if source == "target_id" and not (
                row.target_type == "accounts.user" and str(value) == str(subject_id)
            ):
                value = None
        # PORTABLE classifies safe readable columns and omits all credentials. Here
        # getters decrypt scoped PII for its owner; no encrypted migration blobs or
        # raw PII collector are needed, and no related person is expanded.
        result[column.name] = transform_value(
            dataset.model, source, disposition, value, row=row,
        )
    if dataset.model == "accounts.User" and row.pk in subject_ids:
        result.update({name: getattr(row, name) for name in ACCOUNT_DATES})
    if dataset.model == "makerspaces.MinorProfile" and row.user_id in subject_ids:
        result["guardian_recorded"] = bool(row.guardian_user_id or row.guardian_name)
    return result


def build_subject_archive(job, *, monotonic=time.monotonic):
    tempdir = tempfile.TemporaryDirectory(prefix="spaceworks-subject-")
    path = Path(tempdir.name, "subject.zip")
    remaining = max(0, (job.deadline_at - timezone.now()).total_seconds())
    deadline = monotonic() + remaining
    counts = {}
    try:
        with transaction.atomic(), zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                cursor.execute("SET LOCAL statement_timeout = %s", [max(1, int(remaining * 1000))])
                cursor.execute("SET LOCAL lock_timeout = %s", [max(1, int(remaining * 1000))])
            snapshot = timezone.now()
            from apps.operations.cloud_jobs.admission import assert_export
            assert_export(job)
            subject_ids = actor_ids_for(job.requested_by)
            own = OwnAddresses(job.requested_by)
            for dataset in DATASETS.values():
                if dataset.fidelity is not Fidelity.PORTABLE:
                    continue
                # Preserve the reviewed fields, but use the ordinary plaintext getter
                # instead of the PORTABLE archive's encryption/remapping machinery.
                dataset = replace(dataset, fidelity=Fidelity.REDACTED)
                model = apps.get_model(dataset.model)
                query = subject_query(model, job.requested_by, job.makerspace_id, addresses=own)
                count = 0
                with archive.open(dataset.path.removesuffix(".csv") + ".json", "w") as output:
                    output.write(b"[")
                    for row in query.order_by("pk").iterator(chunk_size=settings.DATA_EXPORT_PAGE_SIZE):
                        if monotonic() >= deadline:
                            raise ExportDeadlineExceeded(dataset.path, sum(counts.values()) + count)
                        value = project_subject_row(dataset, row, job.requested_by_id, subject_ids=subject_ids)
                        if count:
                            output.write(b",")
                        output.write(json.dumps(value, cls=DjangoJSONEncoder, ensure_ascii=False).encode())
                        count += 1
                    output.write(b"]")
                counts[dataset.model] = count
            from .subject_runtime import runtime_projections, runtime_record
            for label, query in runtime_projections(job.requested_by, job.makerspace_id):
                count = 0
                with archive.open("runtime_activity/" + label + ".json", "w") as output:
                    output.write(b"[")
                    for row in query.iterator(chunk_size=settings.DATA_EXPORT_PAGE_SIZE):
                        if monotonic() >= deadline:
                            raise ExportDeadlineExceeded(label, sum(counts.values()) + count)
                        if count:
                            output.write(b",")
                        value = runtime_record(label, row, subject_ids)
                        output.write(json.dumps(value, cls=DjangoJSONEncoder).encode())
                        count += 1
                    output.write(b"]")
                counts[label] = count
            for label, query, fields in own_rows(job.requested_by, job.makerspace_id):
                count = 0
                with archive.open("own_records/" + label + ".json", "w") as output:
                    output.write(b"[")
                    for row in query.iterator(chunk_size=settings.DATA_EXPORT_PAGE_SIZE):
                        if monotonic() >= deadline:
                            raise ExportDeadlineExceeded(label, sum(counts.values()) + count)
                        if count:
                            output.write(b",")
                        hidden = hidden_columns(label, row, subject_ids)
                        value = {name: own_value(label, row, name) for name in fields if name not in hidden}
                        output.write(json.dumps(value, cls=DjangoJSONEncoder, ensure_ascii=False).encode())
                        count += 1
                    output.write(b"]")
                counts[label] = count
            # M17: the account-level global profile is the person's own data too (decision 336f).
            from .subject_account_profile import account_profile_records
            for section, rows in account_profile_records(job.requested_by).items():
                archive.writestr(f"account_profile/{section}.json", json.dumps(
                    rows, cls=DjangoJSONEncoder, ensure_ascii=False))
                counts[f"account_profile.{section}"] = len(rows)
            manifest = {
                "kind": "subject_access", "registry_version": REGISTRY_VERSION,
                "makerspace_id": job.makerspace_id, "subject_id": job.requested_by_id,
                "snapshot_at": snapshot.isoformat(), "row_counts": counts,
                "total_rows": sum(counts.values()),
                "omissions": "Credentials, other people's identities, tenant configuration, "
                             "anonymous records without proven ownership, and photo/file bytes.",
            }
            with override_for(user=job.requested_by):
                manifest["left_out"] = left_out_report()
            archive.writestr("manifest.json", json.dumps(manifest, cls=DjangoJSONEncoder))
        return path, manifest, tempdir
    except Exception:
        tempdir.cleanup()
        raise
