"""The sole track/prize/round-definition writer. Round config freezes at open."""

from django.utils.translation import gettext
from django.http import Http404
from rest_framework.exceptions import ValidationError

from .boundary import audit, changed, command, envelope, mutation, owned
from .errors import invalid
from .models_definitions import HackathonPrize, HackathonTrack, JudgingCriterion, JudgingRound
from .pairwise_projection import require_pairwise
from .ports import runtime
from .serializers import PrizeInput, RoundInput, TrackInput, validated


def save_definition(event_id, *, actor, kind, data, object_id=None):
    model, serializer = {"tracks": (HackathonTrack, TrackInput), "prizes": (HackathonPrize, PrizeInput),
                         "judging-rounds": (JudgingRound, RoundInput)}[kind]
    values = validated(serializer, data, partial=object_id is not None)
    with mutation(event_id, actor, capability_command="judging.definitions_workflow.save_definition", capability_context={'kind': kind, 'object_id': object_id, 'data': data}) as (event, _):
        def run():
            payload = {key: value for key, value in values.items() if key not in ("operation_id", "expected_version")}
            criteria = payload.pop("criteria", None) if model is JudgingRound else None
            options = {key: payload.pop(key) for key in ("guidance", "exploration") if key in payload}
            panel = payload.pop("panel", None) if model is JudgingRound else None
            creating = object_id is None
            row = model(event=event) if creating else owned(model, event_id, object_id, expected=values["expected_version"])
            previous_mode = getattr(row, "mode", None)
            if creating and values["expected_version"] != 0:
                invalid(gettext("A new definition requires expected_version 0."))
            if model is JudgingRound and row.state != "draft":
                invalid(gettext("Open rounds are frozen. Create a new round to change its rubric."))
            references = payload
            if model is HackathonPrize and ("track_id" in payload or "sponsor_id" in payload):
                references = {"track_id": row.track_id, "sponsor_id": row.sponsor_id, **payload}
            _references(event, references)
            if payload.get("submission_stage_id") is not None:  # #178: a stage of this event.
                from apps.events.submissions.models_stages import SubmissionStage
                if not SubmissionStage.objects.filter(event=event, pk=payload["submission_stage_id"]).exists():
                    raise Http404
            if model is JudgingRound and "pairwise" in (getattr(row, "mode", None), payload.get("mode")):
                require_pairwise(event, hide=False)
            if model is HackathonPrize:
                _guard_prize_money(event, row, payload)
                _guard_prize_awards(row, payload)
            for key, value in payload.items():
                setattr(row, key, value)
            if model is JudgingRound:
                criteria = _validate_round(row, criteria, options)
            if model is HackathonTrack and HackathonTrack.objects.filter(event=event, name=row.name).exclude(pk=row.pk).exists():
                raise ValidationError({"name": gettext("A track already uses this name.")})
            if not creating:
                changed(event, actor, "definition_updated", row)
                if previous_mode is not None and previous_mode != row.mode:
                    audit(event, actor, "round_mode_changed", row, version=row.version, previous=previous_mode, mode=row.mode)
            else:
                row.save()
                audit(event, actor, "definition_created", row, version=row.version)
            if panel is not None:
                from .round_settings import replace_panel
                replace_panel(event, row, panel, actor=actor)
            if criteria is not None:
                row.criteria.all().delete()
                for priority, criterion in enumerate(criteria):
                    JudgingCriterion.objects.create(round=row, priority=priority, **criterion)
            return envelope(row)
        return command(event, actor, values, path=f"{kind}/{object_id if object_id is not None else ''}", run=run)


def _guard_prize_money(event, row, payload):
    """The amount fits the currency; once any payout exists the amount and kind are fixed (409 prize_locked)."""
    from .errors import ProgrammeError
    from .prize_precision import require_precision
    if payload.get("amount_per_winner") is not None:
        require_precision("amount_per_winner", payload["amount_per_winner"], event.makerspace)
    if not row.pk:
        return
    changing = any(key in payload and payload[key] != getattr(row, key) for key in ("amount_per_winner", "kind"))
    if changing:
        from .models_payouts import HackathonPrizePayout
        if HackathonPrizePayout.objects.filter(prize=row).exists():
            raise ProgrammeError("prize_locked", gettext("A payout exists for this prize, so its amount and kind are fixed."))


def _guard_prize_awards(row, payload):
    """FLOW-EVENTS: once a result awards this prize its slot count and track are fixed (409 prize_locked).

    A published award is history. Lowering `award_count` below an awarded rank, or moving the prize to a
    track the winning project is not in, would leave the announced result contradicting its own prize.
    """
    if not row.pk:
        return
    from django.db.models import Max
    from .errors import ProgrammeError
    from .models_results import EventAward
    awards = EventAward.objects.filter(prize=row)
    if not awards.exists():
        return
    lowered = "award_count" in payload and payload["award_count"] < (awards.aggregate(top=Max("rank"))["top"] or 0)
    moved = "track_id" in payload and payload["track_id"] != row.track_id
    if lowered or moved:
        raise ProgrammeError("prize_locked", gettext("A result already awards this prize, so its award slots and track are fixed."))


def _validate_round(row, criteria, options):
    """Mode rules. Returns the criteria to write ([] clears a rubric left over from another mode)."""
    if row.opens_at and row.closes_at and row.closes_at <= row.opens_at:
        raise ValidationError({"closes_at": gettext("The end must follow the start.")})
    if JudgingRound.objects.filter(event_id=row.event_id, key=row.key).exclude(pk=row.pk).exists():
        raise ValidationError({"key": gettext("This round key is already in use.")})
    existing = list(row.criteria.all()) if row.pk else []
    if row.mode == "weighted_1_5" and not (criteria or existing):
        raise ValidationError({"criteria": gettext("Provide an anchored weighted rubric.")})
    if row.mode in ("top3", "pairwise") and row.normalization != "none":
        raise ValidationError({"normalization": gettext("Z-score normalization is only available for weighted scoring.")})
    if row.mode != "pairwise":
        if options:
            raise ValidationError({key: "This setting applies to pairwise rounds only." for key in options})
        row.configuration = {}
        return criteria
    if criteria:
        raise ValidationError({"criteria": gettext("Pairwise rounds compare projects directly and use no rubric.")})
    # Draft-only pairwise settings; opening the round freezes them with the CrowdBT parameters.
    draft = {"guidance": row.configuration.get("guidance", ""),
             "pairwise": {"exploration": row.configuration.get("pairwise", {}).get("exploration", 0.1)}}
    if "guidance" in options:
        draft["guidance"] = options["guidance"]
    if "exploration" in options:
        draft["pairwise"]["exploration"] = float(options["exploration"])
    row.configuration = draft
    return [] if existing else None


def _references(event, payload):
    section_id = payload.get("website_section_id")
    if section_id:
        from apps.events.models_website import EventPageSection
        if not EventPageSection.objects.filter(pk=section_id, page__event_id=event.pk).exists():
            raise Http404
    track_id = payload.get("track_id")
    if track_id and not HackathonTrack.objects.filter(event=event, pk=track_id).exists():
        raise Http404
    sponsor_id = payload.get("sponsor_id")
    if sponsor_id:
        sponsor = runtime().sponsor(sponsor_id)
        if sponsor.event_id != event.pk or not sponsor.active:
            raise Http404
        track_id = payload.get("track_id")
        if track_id and track_id not in sponsor.track_ids:
            raise ValidationError({"sponsor_id": gettext("The sponsor must cover this prize's track.")})
