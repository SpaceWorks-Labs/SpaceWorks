"""Decision 989: the forms engine's file resolver and the single attachment when answers are saved.

`resolver(...)` is passed to `validate_answers(..., context="application", file_resolver=...)`; it recomputes
every property of a reference from the row (owner, space, question, purpose, generation, hash, size, type, readiness)
and trusts nothing the client sent but the three identifying values. `attach(...)` runs in the same transaction as
the answers write: it binds each referenced `ready` upload to the request once, and removes an upload the person
replaced on a resubmission. Rows are locked by the resolver, so a reference cannot change between check and attach.
"""
import json

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from apps.core.lock_order import lock_makerspaces
from apps.audit import services as audit
from apps.makerspaces import application_files as files
from apps.makerspaces.models import MembershipApplicationFile as File
from apps.makerspaces.models_application_files import PURPOSE


def resolver(user, makerspace_id, request=None, uploader=None):
    """The `file_resolver` callable for one applicant. Must run inside a transaction (it locks the rows).

    `uploader` (a staff member filling a walk-in's form at the desk) owns the staged files instead of the applicant;
    `attach` then hands them to the applicant."""
    def check(*, question, reference):
        if (user is None or question.get("file", {}).get("purpose") != PURPOSE
                or question.get("visibility") == "server"):
            return False
        row = File.objects.select_for_update().filter(
            pk=reference["asset_id"], makerspace_id=makerspace_id, owner=uploader or user, question_id=question["id"],
            purpose=PURPOSE, generation=reference["generation"], sha256=reference["sha256"]).first()
        if row is None or row.scan_status not in ("clean", "skipped"):
            return False
        mine = request is not None and row.request_id == request.pk
        if not ((row.state == File.State.READY and row.request_id is None)
                or (row.state == File.State.ATTACHED and mine)):
            return False
        if row.state == File.State.READY and row.expires_at and row.expires_at <= timezone.now():
            return False
        return (row.actual_bytes is not None and row.actual_bytes <= question["file"]["max_bytes_each"]
                and row.canonical_mime in files.allowed_mimes(question))
    return check


def has_file_questions(schema):
    return isinstance(schema, dict) and any(
        q.get("type") == "file" for q in schema.get("questions", ()))


def _referenced(encoded):
    snapshot = json.loads(encoded) if encoded else None
    refs = {}
    for answer in (snapshot or {}).get("answers", ()):
        if isinstance(answer, dict) and answer.get("type") == "file":
            for ref in answer.get("value") or ():
                refs[ref["asset_id"]] = answer["id"]
    return refs


def attach(request, user, encoded, uploader=None):
    """Bind the saved answers' uploads to `request`; release the ones the person dropped. Same transaction."""
    from apps.makerspaces import application_files_erase as erase
    refs = _referenced(encoded)
    with transaction.atomic():
        lock_makerspaces((request.makerspace_id,), role="write")
        mine = Q(makerspace_id=request.makerspace_id, owner=uploader or user, pk__in=list(refs)) | Q(request=request)
        rows = {row.pk: row for row in File.objects.select_for_update().filter(mine)}
        for asset_id, question_id in refs.items():
            row = rows.get(asset_id)
            ok = row is not None and (row.state == File.State.ATTACHED and row.request_id == request.pk
                                      or row.state == File.State.READY and row.request_id is None)
            if not ok:
                raise ValidationError({"application_answers": {question_id: [gettext("This file is unavailable.")]}})
            if row.state == File.State.READY:
                row.state, row.request, row.attached_at, row.expires_at = File.State.ATTACHED, request, timezone.now(), None
                row.owner = user  # a desk upload becomes the applicant's file
                row.save(update_fields=["state", "request", "attached_at", "expires_at", "owner"])
                audit.record(uploader or user, "membership.application_file_attached", makerspace=request.makerspace,
                             target=request, meta={"question": row.question_id, "by_staff": bool(uploader)})
        for row in rows.values():
            if row.pk not in refs and row.request_id == request.pk and row.state == File.State.ATTACHED:
                erase.mark(row, reason="replaced", actor=user)
