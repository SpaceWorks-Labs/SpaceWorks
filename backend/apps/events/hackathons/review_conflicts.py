"""`review_workflow.conflicted` for many reviewer/application pairs with a fixed number of queries."""
from .admission_ports import ports
from .review_models import ApplicationReviewConflict
from .team_models import HackathonTeamMember


def conflicted_pairs(event_id, reviewer_ids, applications):
    """The (reviewer_id, application_id) pairs that are conflicted: the same rules as `conflicted`."""
    reviewer_ids, by_id = set(reviewer_ids), {a.pk: a for a in applications}
    if not reviewer_ids or not by_id:
        return set()
    teams_of = {}
    for member_id, team_id in HackathonTeamMember.objects.filter(
            event_id=event_id, state="active",
            member_id__in={a.member_id for a in by_id.values()} | reviewer_ids).values_list("member_id", "team_id"):
        teams_of.setdefault(member_id, set()).add(team_id)
    found = {(reviewer, a.pk) for reviewer in reviewer_ids for a in by_id.values()
             if reviewer == a.member_id or teams_of.get(reviewer, set()) & teams_of.get(a.member_id, set())}
    found |= set(ApplicationReviewConflict.objects.filter(
        event_id=event_id, reviewer_id__in=reviewer_ids, application_id__in=by_id,
    ).values_list("reviewer_id", "application_id"))
    bulk = ports().subject_conflicts
    if bulk is not None:
        return found | bulk(event_id=event_id, reviewer_ids=tuple(reviewer_ids), application_ids=tuple(by_id))
    return found | {(reviewer, pk) for reviewer in reviewer_ids for pk in by_id
                    if ports().subject_conflict(event_id=event_id, reviewer_id=reviewer, application_ids=(pk,))}
