"""Selected-revision disclosure and private byte reads reauthorize every chunk."""
from datetime import timedelta
from pathlib import PurePosixPath
from unicodedata import normalize
from urllib.parse import quote
from django.utils import timezone
from django.http import HttpResponse, StreamingHttpResponse
from apps.accounts import rbac
from apps.accounts.reauthentication import binding
from apps.events import event_authority
from apps.makerspaces.member_unit_scope import require_user_in_scope
from apps.forms_schema.sensitive_policy import permitted_questions
from apps.makerspaces.private_upload_transport import ObjectLocator, resolve_range, stream_private, PrivateTransportError
from apps.payments.event_payouts.errors import require
from .definition_models import EventStageForm
from .publication import live_revision
from .upload_models import StageFormAsset
from .http import member_event

DOWNLOAD_EXTENSIONS = {"application/pdf": ("pdf",), "image/jpeg": ("jpg", "jpeg", "jpe"),
                       "image/png": ("png",), "image/heic": ("heic", "heif")}


def reference_matches(asset, reference):
    return reference == {"asset_id": asset.pk, "generation": asset.generation, "sha256": asset.sha256}


def inaccessible_file(finance, organizer):
    require(finance, "finance_required", status=403)
    require(organizer, "permission_denied", status=403)
    require(False, "not_found", status=404)


def project_references(*, response, selected, question, references, owner=False, finance=False):
    result = []
    for asset in StageFormAsset.objects.filter(assignment=response.assignment, question_id=question["id"],
        form_revision_id=selected.form_revision_id if selected else response.form_revision_id,
        pk__in=[ref["asset_id"] for ref in references]):
        if not any(reference_matches(asset, ref) for ref in references):
            continue
        if owner:
            path = f"/api/v1/member/makerspaces/{response.event.makerspace_id}/events/{response.event_id}/stage-forms/{response.assignment.stage_form_id}/files/{asset.pk}/download/"
        else:
            path = f"/api/v1/admin/events/{response.event_id}/stage-files/{asset.pk}/download/?response_revision={selected.revision}"
        # Staff projections contain only an opaque authorized route, no raw IDs,
        # hashes, object locators or the user's original filename.
        reference = {"download_url": path, "mime": asset.canonical_mime, "bytes": asset.actual_bytes}
        if owner:
            reference.update(asset_id=asset.pk, generation=asset.generation, sha256=asset.sha256,
                             filename=asset.original_filename)
        result.append(reference)
    return result


def authorize(request, *, event_id, asset_id, makerspace_id=None, stage_form_id=None, staff=False, include_filename=False):
    from apps.makerspaces.guards import require_module
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    from apps.presence.guard import require_active_principal
    if not staff:
        member_event(request, event_id, makerspace_id,
            action=f"stage_file.complete:{asset_id}", stage_form_id=stage_form_id)
    else:
        from apps.events.models import Event
        from apps.events.services_preflight import fresh_actor
        from apps.accounts.native_session import is_native_session
        actor = fresh_actor(request.user)
        actor.native_device_session = is_native_session(request.user)
        event = event_authority.visible_events(actor, Event.objects.select_related("makerspace")).filter(pk=event_id).first()
        require(event is not None, "not_found", status=404)
        finance = rbac.can(actor, rbac.Action.VIEW_FINANCE, event.makerspace_id)
        organizer = rbac.can(actor, rbac.Action.VIEW_AUDIT, event.makerspace_id) and (
            rbac.can(actor, rbac.Action.MANAGE_EVENTS, event.makerspace_id)
            or event_authority.can(actor, event, "manage_registrations"))
        require(finance or organizer, "permission_denied", status=403)
        request.user = actor
        # A missing opaque ID has the same refusal as a file outside the caller's
        # disclosure path. Only authorization metadata is read before this policy.
        metadata = StageFormAsset.objects.filter(pk=asset_id, event_id=event_id).values(
            "question_id", "form_revision__schema", "assignment__stage_form_id").first()
        if metadata is None:
            inaccessible_file(finance, organizer)
        schema = metadata["form_revision__schema"]
        live = live_revision(EventStageForm.objects.get(pk=metadata["assignment__stage_form_id"])).schema
        question = next((q for q in schema["questions"] if q["id"] == metadata["question_id"]), {})
        current = next((q for q in live["questions"] if q["id"] == metadata["question_id"]), {})
        viewer = "finance" if question.get("sensitive") or current.get("sensitive") else "organizer"
        if viewer == "finance":
            require(finance, "finance_required", status=403)
        else:
            require(organizer, "permission_denied", status=403)
        allowed = {q["id"] for q in permitted_questions(schema, viewer=viewer, current_schema=live)}
        if metadata["question_id"] not in allowed:
            # A withdrawn disclosure answers like a missing ID before any module or
            # event-authority check can reveal the switch state.
            inaccessible_file(finance, organizer)
        if viewer == "organizer":
            event_authority.require(request.user, event, "manage_registrations")
            require(rbac.can(request.user, rbac.Action.VIEW_AUDIT, event.makerspace_id), "audit_required", status=403)
    asset = StageFormAsset.objects.select_related("event__makerspace", "assignment__stage_form").get(pk=asset_id, event_id=event_id)
    if not staff:
        require(asset.owner_member_id == request.user.pk and asset.assignment.stage_form_id == stage_form_id, "not_found", status=404)
    else:  # decision 2237: another unit's files are as absent as a missing one
        require_user_in_scope(request.user, asset.event.makerspace_id, asset.owner_member_id,
                              rbac.Action.VIEW_FINANCE if viewer == "finance" else rbac.Action.MANAGE_EVENTS)
    require_module(asset.event.makerspace, "events")
    assert_write_allowed(asset.event.makerspace_id)
    require_active_principal(request.user, asset.event.makerspace)
    if staff:
        binding(request)
        try:
            raw = request.query_params["response_revision"]
            require(raw.isascii() and raw.isdecimal() and len(raw) <= 10 and int(raw) > 0, "invalid_revision", status=400)
            revision = int(raw)
        except (KeyError, ValueError, TypeError):
            require(False, "selected_revision_required", status=400)
        from .upload_snapshot import selected_snapshot
        with selected_snapshot(actor, event, asset, revision) as (selected, snapshot):
            require(asset.question_id in allowed and selected.form_revision_id == asset.form_revision_id and any(
                answer["id"] == asset.question_id and answer["type"] == "file" and any(reference_matches(asset, ref)
                for ref in answer["value"]) for answer in snapshot["answers"]), "not_found", status=404)
            _require_available(asset)
            return (asset, asset.original_filename) if include_filename else asset
    _require_available(asset)
    if include_filename:
        from .views_member import owner_read
        return asset, owner_read(asset.event, request.user, asset.assignment.response, lambda: asset.original_filename)
    return asset


def _require_available(asset):
    require(asset.expired_at is None and (asset.expires_at is None or timezone.now() < asset.expires_at)
            and asset.state not in ("expired", "deleting", "deleted"), "stage_file_expired", status=410)
    require(asset.state in ("ready", "attached") and asset.scan_status in ("clean", "skipped"), "stage_file_unavailable")


def download(request, **kwargs):
    from .storage import storage
    asset, filename = authorize(request, include_filename=True, **kwargs)
    try:
        byte_range = resolve_range(request.headers.get("Range"), asset.actual_bytes)
    except PrivateTransportError:
        response = HttpResponse(status=416)
        response["Content-Range"] = f"bytes */{asset.actual_bytes}"
        return response
    until = min(asset.expires_at or timezone.now() + timedelta(minutes=15), timezone.now() + timedelta(minutes=15))
    store = storage()
    stream = stream_private(locator=ObjectLocator(bucket=store.bucket, key=asset.object_key,
        version_id=asset.final_version_id or None), byte_range=byte_range, reader=store.read_range,
        authorize=lambda: authorize(request, **kwargs), clock=timezone.now, not_after=until)
    response = HttpResponse() if request.method == "HEAD" else StreamingHttpResponse(stream)
    response.status_code = 206 if byte_range.partial else 200
    response["Content-Type"] = asset.canonical_mime
    response["Content-Length"] = str(byte_range.length)
    response["Accept-Ranges"] = "bytes"
    if byte_range.partial:
        response["Content-Range"] = byte_range.content_range
    extensions = DOWNLOAD_EXTENSIONS.get(asset.canonical_mime, ("bin",))
    fallback = f"stage-file-{asset.pk}.{extensions[0]}"
    original = PurePosixPath(filename.replace("\\", "/")).name
    normalized = normalize("NFKC", original)
    if (normalized.strip(" .") and original.isprintable() and normalized.isprintable()
            and not any(char in normalized for char in "/\\:")):
        name = PurePosixPath(original)
        if name.suffix[1:].lower() not in extensions:
            original = f"{name.stem}.{extensions[0]}"
        response["Content-Disposition"] = f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(original, safe='')}"
    else:
        response["Content-Disposition"] = f'attachment; filename="{fallback}"'
    response["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return response
