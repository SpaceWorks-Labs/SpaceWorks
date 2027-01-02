"""Decision 989: applicant upload of application-form FILE questions (presign, then one `complete`).

    presign   -> no row yet; the browser may write ONLY `staging/<key>` (exact size + MIME bound). The key embeds the
                 owner's id, so nobody can claim another person's staged upload.
    complete  -> the server reads the staged bytes, decodes them as the declared type, hashes them, scans them
                 (when a scanner is configured), writes the FINAL key once, deletes the staged copy; row created `ready`
                 (so every row, hence every backed-up or migrated row, has a final object)
    answers   -> `application_files_attach` binds a `ready` row to the request exactly once (state `attached`)

The final key is never client-writable, so an accepted file cannot be swapped through a presign that is still valid.
Bytes and quota are charged at `complete` through the same reservation seam card photos use.
"""
from datetime import timedelta
import uuid

from django.conf import settings
from django.db import transaction
from django.http import Http404
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import APIException, ValidationError

from apps.core.lock_order import lock_makerspace, lock_makerspaces
from apps.audit import services as audit
from apps.evidence import storage
from apps.forms_schema.file_values import FILE_MIME_TYPES
from apps.makerspaces.application_files_validation import FileRefused, inspect
from apps.makerspaces.models import MembershipApplicationFile as File
from apps.makerspaces.models_application_files import MAX_BYTES, PURPOSE

PENDING_TTL = timedelta(hours=24)
MAX_PENDING = 10  # unattached uploads one person may hold in one space


class ScannerUnavailable(APIException):
    status_code = 503
    default_code = "application_file_scanner_unavailable"
    default_detail = "The file could not be checked right now. Try again shortly."


def refuse(code, message):
    return ValidationError({"code": code, "detail": message})


def file_question(schema, question_id):
    """The `file` question (purpose `application_form_file`, not staff-only) or a typed 400."""
    questions = schema.get("questions", ()) if isinstance(schema, dict) else ()
    question = next((q for q in questions if q.get("id") == question_id), None)
    if (question is None or question.get("type") != "file" or question.get("visibility") == "server"
            or (question.get("file") or {}).get("purpose") != PURPOSE):
        raise refuse("application_file_question_invalid", gettext("That question does not take a file."))
    return question


def allowed_mimes(question):
    return tuple(question["file"].get("mime_types") or FILE_MIME_TYPES)


def project(row):
    return {"asset_id": row.pk, "generation": row.generation, "state": row.state, "question_id": row.question_id,
            "expected_bytes": row.expected_bytes, "actual_bytes": row.actual_bytes,
            "canonical_mime": row.canonical_mime, "sha256": row.sha256}


def _token(user, key_token, space):
    """`<owner id>-<uuid hex>` -> the final key, or a typed 400. The owner id in the key stops a claim of someone else's upload."""
    token = str(key_token or "")
    owner, _, rest = token.partition("-")
    if owner != str(user.pk) or len(rest) != 32 or not all(c in "0123456789abcdef" for c in rest):
        raise refuse("application_file_not_uploaded", gettext("Upload not found; upload the file first."))
    return f"application-files/{space.pk}/{token}"


def _require_pending_room(user, space):
    pending = File.objects.filter(makerspace=space, owner=user, request__isnull=True, state=File.State.READY).count()
    if pending >= MAX_PENDING:
        raise refuse("application_file_limit", gettext("Finish or remove your earlier uploads first."))


@transaction.atomic
def create_upload(user, space, question, *, size, content_type):
    """Sign the STAGING key for one upload. No row exists until `complete`. Raises `storage.StorageUnavailable`."""
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    assert_write_allowed(space.pk)  # a space frozen for a move accepts no new uploads
    config = question["file"]
    if (type(size) is not int or not 0 < size <= min(MAX_BYTES, config["max_bytes_each"])
            or content_type not in allowed_mimes(question)):
        raise refuse("application_file_invalid", gettext("That file type or size is not accepted for this question."))
    _require_pending_room(user, space)
    token = f"{user.pk}-{uuid.uuid4().hex}"
    key = f"application-files/{space.pk}/{token}"
    upload = storage.presigned_upload(key, content_type, max_bytes=config["max_bytes_each"], exact_bytes=size)
    return {"file_key": token, "question_id": question["id"], "expected_bytes": size, "content_type": content_type, **upload}


def _scan(data):
    backend = getattr(settings, "EVENT_ASSET_SCAN_BACKEND", "none")
    if backend == "none":
        return "skipped"
    try:
        from apps.events.submissions.errors import SubmissionError
        from apps.events.submissions.scanning import scan
    except ImportError as exc:  # a configured scanner that cannot run refuses; it never silently skips
        raise ScannerUnavailable() from exc

    class _Reader:
        size = len(data)

        def chunks(self, chunk_size=65536):
            for start in range(0, len(data), chunk_size):
                yield data[start:start + chunk_size]

    try:
        result = scan(_Reader(), backend=backend, host=getattr(settings, "EVENT_ASSET_CLAMAV_HOST", None),
                      port=getattr(settings, "EVENT_ASSET_CLAMAV_PORT", 3310))
    except SubmissionError as exc:
        raise ScannerUnavailable() from exc
    if result.status not in ("clean", "skipped"):
        raise refuse("application_file_infected", gettext("That file did not pass the security check."))
    return result.status


def _replay(user, question, key):
    existing = File.objects.filter(object_key=key).first()
    if existing is None:
        return None
    if existing.owner_id != user.pk or existing.question_id != question["id"] or existing.state == File.State.DELETING:
        raise Http404()
    return project(existing)


def complete(user, space, question, *, file_key, size, content_type, by_staff=False):
    """Validate and promote the staged bytes once, then create the row. Repeating a finished call returns the same row.

    Storage and the scanner run with no row lock; the per-key fence serialises a double submit and the short
    transaction checks again. A crash after the write leaves the upload's unconverted reservation, whose expiry
    sweep deletes the staged and the final object.
    """
    from apps.card_designs.storage import get_bytes, put_bytes
    from apps.makerspaces.limits_uploads import charge_upload
    from apps.makerspaces.storage_reservations import object_operation
    from apps.tenant_migration.gate_runtime import assert_write_allowed, boundary_tenant_write
    key = _token(user, file_key, space)
    # The gate stays held from the first storage write to the row; no row lock is held for storage.
    with boundary_tenant_write(space.pk), object_operation(key):
        if (done := _replay(user, question, key)) is not None:
            return done
        config = question["file"]
        if (type(size) is not int or not 0 < size <= min(MAX_BYTES, config["max_bytes_each"])
                or content_type not in allowed_mimes(question)):
            raise refuse("application_file_invalid", gettext("That file type or size is not accepted for this question."))
        _require_pending_room(user, space)
        staged = storage.staging_key(key)
        actual = storage.object_size(staged)
        if not actual:
            raise refuse("application_file_not_uploaded", gettext("Upload not found; upload the file first."))
        if actual != size:
            storage.delete_object(staged)
            raise refuse("application_file_size_mismatch", gettext("The uploaded file is not the size that was declared."))
        data = get_bytes(staged, size)
        try:
            result = inspect(data, declared_mime=content_type, expected_bytes=size)
        except FileRefused as exc:
            storage.delete_object(staged)
            raise refuse(exc.code, gettext("That file could not be read as the type it claims to be.")) from exc
        try:
            status = _scan(data)
        except ValidationError:
            storage.delete_object(staged)
            raise
        put_bytes(key, data, result["canonical_mime"])
        try:
            with transaction.atomic():
                assert_write_allowed(space.pk)
                locked = lock_makerspace(space.pk, role="write", no_key=True)
                if (done := _replay(user, question, key)) is not None:
                    return done
                _require_pending_room(user, locked)
                charge_upload(locked, size, object_key=key)
                now = timezone.now()
                row = File.objects.create(
                    makerspace=locked, owner=user, question_id=question["id"], state=File.State.READY,
                    expected_bytes=size, declared_mime=content_type, object_key=key, scan_status=status,
                    ready_at=now, expires_at=now + PENDING_TTL, **result)
                audit.record(user, "membership.application_file_uploaded", makerspace=locked, target=row,
                             meta={"question": question["id"], "by_staff": bool(by_staff)})
                transaction.on_commit(lambda: storage.delete_object(staged), robust=True)
                return project(row)
        except APIException:
            storage.delete_object(key)  # refused (quota, pending cap): no row will ever name these bytes
            raise


def discard(user, space, asset_id):
    """Remove one of the person's own unattached uploads (a replaced or abandoned choice)."""
    from apps.makerspaces import application_files_erase as erase
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    with transaction.atomic():
        assert_write_allowed(space.pk)
        lock_makerspaces((space.pk,), role="write")
        row = File.objects.select_for_update().filter(
            pk=asset_id, makerspace=space, owner=user, request__isnull=True).first()
        if row is None:
            raise Http404()
        erase.mark(row)
