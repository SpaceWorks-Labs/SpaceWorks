"""Team and mentor names beside the ids that organiser mentoring lists return (screens-03 F4).

Teams are named from the event the caller was already authorised for. A mentor's name follows the people rules of
`with_people`: empty outside a unit-limited actor's unit, masked for a superadmin without a window. Three queries
per list at most, never one per row.
"""


def with_names(rows, *, actor, event):
    """Set `team_name` where a row has `team_id`, and `mentor_name` where it has `mentor_assignment_id`."""
    from apps.events.contributions.models_roles import EventRoleAssignment
    from apps.events.hackathons.team_models import HackathonTeam
    from apps.events.judging.people_names import with_people
    rows = list(rows)
    team_ids = {row["team_id"] for row in rows if "team_id" in row}
    mentor_ids = {row["mentor_assignment_id"] for row in rows if "mentor_assignment_id" in row}
    teams = dict(HackathonTeam.objects.filter(event=event, pk__in=team_ids).values_list("pk", "name")) if team_ids else {}
    people = [{"role": pk, "member_id": member_id} for pk, member_id in EventRoleAssignment.objects.filter(
        event=event, pk__in=mentor_ids).values_list("pk", "member_id")] if mentor_ids else []
    mentors = {row["role"]: row["name"] for row in with_people(people, actor=actor, event=event, fields={"member_id": "name"})}
    for row in rows:
        if "team_id" in row:
            row["team_name"] = teams.get(row["team_id"], "")
        if "mentor_assignment_id" in row:
            row["mentor_name"] = mentors.get(row["mentor_assignment_id"], "")
    return rows
