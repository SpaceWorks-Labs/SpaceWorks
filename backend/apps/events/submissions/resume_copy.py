from .api_runtime import runtime
from .asset_workflow import initialize_asset
from .ports import boundary
from .workflow import canonical_digest


def copy_from_saved(*, actor, event_id, operation_id, saved_asset_id, saved_detail_version):
    digest = canonical_digest({"from_saved": {"saved_asset_id": saved_asset_id, "saved_detail_version": saved_detail_version}})
    port = boundary()
    with port.locked(actor=actor, event_id=event_id, team_id=None, action="upload"):
        replay = port.receipt(event_id=event_id, actor_id=actor.pk, operation_id=operation_id, digest=digest)
        if replay is not None:
            return {"asset_id": replay["asset_id"], "event_id": event_id, "state": replay["state"]}
    # Account preparation/KMS always precedes event transaction/locks.
    prepared = prepare_saved(actor=actor, event_id=event_id, saved_asset_id=saved_asset_id,
                             saved_detail_version=saved_detail_version)
    result = initialize_asset(actor=actor, event_id=event_id, team_id=None, operation_id=operation_id,
        request_digest=digest,
        participant=True, saved_source={"saved_asset_id": saved_asset_id, "saved_detail_version": saved_detail_version},
        data={"filename": prepared.filename, "mime": "application/pdf", "bytes": prepared.size_bytes,
              "group": "resume", "subtype": "pdf"})
    return {"asset_id": result["asset_id"], "event_id": event_id, "state": "copying"}


def prepare_saved(*, actor, event_id, saved_asset_id, saved_detail_version):
    """Decision 591(g): the owner's saved-resume account preparation runs inside its own
    fresh admission - the upload command's metadata standing and live switches - before
    any event transaction; the receipt lookup's grant above ends with its locks."""
    from apps.events.models import Event
    from apps.events.services_write_boundary import read_boundary
    port = boundary()
    event = Event.objects.filter(pk=event_id).first()
    if event is None:
        from .errors import SubmissionError
        raise SubmissionError("not_found", 404)
    with read_boundary(event, actor=actor, command="submissions.resume_copy.prepare_saved",
                       revalidate=lambda fresh: port.preflight(actor=actor, event_id=fresh.pk, team_id=None, action="upload")):
        return runtime().saved_resume_provider.prepare(actor_id=actor.pk, saved_asset_id=saved_asset_id,
                                                       saved_detail_version=saved_detail_version)
