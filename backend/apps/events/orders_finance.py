"""Which event an L6 charge belongs to, for the per-event finance views (#100).

A series-pass order names no single event; its money stays domain `events` with no
event id, like a ledger receipt that names none.
"""


def subject_event_ids(subjects, *, makerspace_id=None):
    """Map one tenant's charge subjects to their own events."""
    from .models import EventOrder, EventRegistration, EventVenueFee, HackathonSubmission, HackathonTeam

    models = {"event_order": EventOrder, "event_venue_fee": EventVenueFee, "submission_fee": HackathonSubmission,
              "team_registration": HackathonTeam, "event_deposit": EventRegistration,
              "event_registration": EventRegistration}
    wanted = {subject: set() for subject in models}
    for subject_type, subject_id in subjects:
        if subject_type in wanted:
            wanted[subject_type].add(subject_id)
    found = {}
    for subject, model in models.items():
        if wanted[subject]:
            rows = model.objects.filter(pk__in=wanted[subject])
            if makerspace_id is not None:
                rows = rows.filter(event__makerspace_id=makerspace_id)
            found.update({(subject, pk): event_id for pk, event_id in rows.values_list("pk", "event_id")})
    return found
