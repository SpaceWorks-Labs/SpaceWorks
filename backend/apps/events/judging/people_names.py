"""Names beside the account ids that staff money and signal lists return (screens-03 F4).

The caller has already authorised the rows. A name is still withheld (empty) when the person is
outside a unit-limited actor's unit, and masked for a platform superadmin without an open window.
One query per list, never one per row.
"""


def with_people(rows, *, actor, event, fields):
    """Set `name_key` from `id_key` on every row, for each pair in `fields` ({id_key: name_key})."""
    from apps.accounts.models import User
    from apps.accounts.pii_presentation import MASK, pii_visible
    from apps.events.unit_scope import allowed_ids
    rows = list(rows)
    wanted = {row.get(key) for row in rows for key in fields} - {None}
    allowed = allowed_ids(actor, event.makerspace_id) if wanted else None
    if allowed is not None:
        wanted &= allowed
    names = {}
    if wanted:
        visible = pii_visible(actor, event.makerspace_id)
        names = {user.pk: (user.display_name or user.username) if visible else MASK
                 for user in User.objects.filter(pk__in=wanted).only("pk", "display_name", "username")}
    for row in rows:
        for key, name_key in fields.items():
            row[name_key] = names.get(row.get(key), "")
    return rows


def _seated_rounds(event):
    """Judge role id -> the rounds that already hold them, on the panel or with an assignment."""
    from .models_definitions import JudgingPanelSeat
    from .models_scoring import JudgeAssignment
    seated = {}
    for rows in (JudgingPanelSeat.objects.filter(round__event=event), JudgeAssignment.objects.filter(event=event)):
        for judge_id, round_id in rows.values_list("judge_role_assignment_id", "round_id").distinct():
            seated.setdefault(judge_id, set()).add(round_id)
    return seated


def judge_choices(event, *, actor):
    """Every judge of the event for the assignment plan; `active` ones can be given projects now.

    An organiser limited to one unit adds only their unit's judges (`round_settings.require_unit_judges`): the others
    are not `selectable`, except in the rounds that already seat them (`seated_round_ids`)."""
    from apps.events import unit_scope
    from apps.events.contributions.models_roles import EventRoleAssignment
    from .provider_values import active_entitlements
    sources = {}
    for source in active_entitlements(event_id=event.pk).filter(source_kind="role", role_assignment__role="judge",
                                                               permissions__contains=["judge"], event_id=event.pk):
        sources.setdefault(source.role_assignment_id, source)
    allowed = unit_scope.allowed_ids(actor, event.makerspace_id)
    seated = {} if allowed is None else _seated_rounds(event)
    rows = []
    for pk, member_id in EventRoleAssignment.objects.filter(event=event, role="judge").order_by("pk").values_list(
            "pk", "member_id"):
        source = sources.get(pk)
        rows.append({"judge_role_assignment_id": pk, "member_id": member_id, "active": source is not None,
                     "track_ids": list(source.track_ids or ()) if source else [],
                     "selectable": allowed is None or member_id in allowed or member_id == actor.pk,
                     "seated_round_ids": sorted(seated.get(pk, ()))})
    return with_people(rows, actor=actor, event=event, fields={"member_id": "name"})
