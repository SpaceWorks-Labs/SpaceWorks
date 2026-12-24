"""Programme definition clone composition. No applications or live pointers."""

from apps.audit.services import record
from apps.events.hackathons.admission_models import HackathonConfig, HackathonCocRevision
from apps.events.programme_locks import assert_lock_context
from apps.makerspaces.resource_clone import bounded_children, copy_fields

CONFIG_FIELDS = (
    "review_mode", "application_opens_at", "application_closes_at", "application_form",
    "team_mode", "finder_enabled", "team_min", "team_max", "team_lock_at", "team_eligibility",
    "review_count", "blind_review", "review_rubric", "rsvp_days", "offer_capacity",
    "submission_opens_at", "submission_deadline", "submission_grace_minutes", "late_policy",
    "attendance_required", "upload_policy", "upload_policy_version", "storage_budget_bytes",
    "coc_revision", "optional_mlh_schema",
)


def copy_programme_locked(*, source, target, actor, locks):
    assert_lock_context(locks)
    if locks.event_id != target.pk or target.makerspace_id != source.makerspace_id:
        raise ValueError("Clone scope changed.")
    config = HackathonConfig.objects.filter(event=source).first()
    if config:
        # Cloning never enables admission, restores a result or renews retention.
        HackathonConfig.objects.create(event=target, enabled=False, **copy_fields(config, CONFIG_FIELDS))
        for row in bounded_children(HackathonCocRevision.objects.filter(event=source).order_by("pk")):
            HackathonCocRevision.objects.create(event=target, revision=row.revision, body=row.body)
    stages = _copy_stages(source, target)
    from apps.events.contributions.clone import copy_definitions_locked, copy_sponsor_tracks_locked
    from apps.events.judging.clone import copy_definitions_locked as copy_judging
    sponsors = copy_definitions_locked(source=source, target=target, actor=actor, locks=locks)
    tracks = copy_judging(source_event_id=source.pk, target_event=target, actor=actor,
                          sponsor_map=sponsors, locks=locks, stage_map=stages)
    copy_sponsor_tracks_locked(source=source, target=target, sponsors=sponsors, tracks=tracks)
    _copy_stage_forms(source, target, actor=actor, tracks=tracks)
    record(actor, "event.programme.definitions_copied", makerspace=target.makerspace,
           target=target, meta={"source_event_id": source.pk})


def _copy_stage_forms(source, target, *, actor, tracks):
    from django.http import Http404
    from apps.events.staged_forms.definition_models import EventStageForm
    from apps.events.staged_forms.form_provider import append_locked
    from apps.events.staged_forms.publication import staged
    from apps.events.staged_forms.stage_workflow import CONFIG_FIELDS

    definitions = EventStageForm.objects.filter(event=source).select_related("current_revision").order_by("pk")
    for row in bounded_children(definitions):
        view = staged(row)  # the clone is a draft: take what the editor shows
        values = copy_fields(view, CONFIG_FIELDS)
        try:
            values["audience"]["track_ids"] = [tracks[pk] for pk in view.audience["track_ids"]]
        except KeyError as exc:
            raise Http404 from exc
        clone = EventStageForm.objects.create(event=target, created_by=actor, schema_version=row.schema_version, **values)
        if row.current_revision_id:
            schema = {**row.current_revision.schema, "form_id": str(clone.form_id), "revision": 1}
            clone.current_revision = append_locked(event=target, actor=actor, target=clone, schema=schema)
            clone.save(update_fields=["current_revision"])


def _copy_stages(source, target):
    """#178: the stage plan travels with the definitions (never entries, shortlists or extensions)."""
    from copy import deepcopy
    from apps.events.submissions.models_stages import SubmissionStage
    from apps.events.submissions.stage_runtime import STAGE_FIELDS
    mapping = {}
    for row in bounded_children(SubmissionStage.objects.filter(event=source).order_by("position")):
        mapping[row.pk] = SubmissionStage.objects.create(event=target, position=row.position,
            **{key: deepcopy(getattr(row, key)) for key in STAGE_FIELDS}).pk
    return mapping
