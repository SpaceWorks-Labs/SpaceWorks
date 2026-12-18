"""#180 S16: submission stages in the event funnel: per stage, submitted, eligible, shortlisted, advanced.

Counts only (no names), for staff analytics. "Advanced" counts projects of this stage that also
submitted the next one.
"""
from django.db.models import Count, Q

from .models_stages import StageShortlistEntry, SubmissionStageEntry
from .stage_runtime import published_shortlist, stages_for


def stage_funnel(event):
    stages = stages_for(event.pk)
    rows = []
    for index, stage in enumerate(stages):
        entries = SubmissionStageEntry.objects.filter(stage=stage, current_snapshot__isnull=False)
        counts = entries.aggregate(submitted=Count("pk"), eligible=Count("pk", filter=Q(triage="eligible")))
        published = published_shortlist(stage) if stage.shortlist_after else None
        following = stages[index + 1] if index + 1 < len(stages) else None
        advanced = (SubmissionStageEntry.objects.filter(stage=following, current_snapshot__isnull=False,
            submission_id__in=entries.values("submission_id")).count() if following else None)
        rows.append({"position": stage.position, "name": stage.name, **counts,
                     "shortlisted": (StageShortlistEntry.objects.filter(shortlist=published).count()
                                     if published else None),
                     "advanced": advanced})
    return rows
