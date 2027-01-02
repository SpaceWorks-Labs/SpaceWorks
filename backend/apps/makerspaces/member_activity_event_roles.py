"""Which event roles the caller holds in ONE space, so the member area links to them only when they matter."""
from apps.events.hackathons.admission_stage_models import AdmissionStage
from apps.events.speaker_identity_models import EventSpeaker


def event_roles(makerspace, member):
    """Counts of the caller's OWN rows only: open review stages they sit on, speaker slots linked to them."""
    stages = AdmissionStage.objects.filter(
        event__makerspace_id=makerspace.id, event__status="published", state=AdmissionStage.State.OPEN,
        panel__reviewer=member, panel__removed_at__isnull=True,
    ).distinct().count()
    speaker_slots = EventSpeaker.objects.filter(
        event__makerspace_id=makerspace.id, user=member, removed_at__isnull=True,
    ).count()
    return {"application_review_stages": stages, "speaker_slots": speaker_slots}
