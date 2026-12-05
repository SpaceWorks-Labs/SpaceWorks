"""Lane D (events, operations) input facts the sampler cannot derive: GET query facts, body facts and path constants.

`QUERY` is sent on a GET by `d07_factory.prepare` (`Command.query`) and by the role matrix; a list route whose handler refuses a
request without its selector (a staff list is chosen by `entity`) has no valid control without it. Never a way to relax an
expectation: the row's own gate decides the verdict for the chosen value.
"""
# url name -> query facts of the GET control.
QUERY = {
    # SavedViewListCreateView.get: `entity` is required; `members` is gated by manage_members (ENTITY_ACTIONS), a single
    # real action, so the contract is one `all` gate (the entity registry is the source of the action).
    "admin-saved-views": {"entity": "members"},
}


def query_for(operation):
    return dict(QUERY[operation.bare_name]) if operation.method == "GET" and operation.bare_name in QUERY else None


REPORT_STATE = {"report_key": "taken-items", "filters": {}, "columns": []}  # view_audit, previewable, no identity
# url name -> verb -> body facts (the complete input serializer still validates them).
RECIPIENT = {"recipient_emails": ["census-recipient@example.com"], "recipient_roles": [], "recipient_actions": []}
FACTS = {
    "admin-saved-views": {"POST": {"entity": "members", "shared": False, "state": {}}},
    "admin-saved-view-detail": {"PATCH": {"entity": "members", "shared": False, "state": {}}},
    "saved-report-views": {"POST": {"state": REPORT_STATE, "shared": False}},
    "saved-report-view-detail": {"PATCH": {"state": REPORT_STATE, "shared": False}},
    # A schedule needs one recipient (an external address: staff recipients are checked against live selectors); the sampler
    # invents an unknown recipient role.
    "report-schedules": {"POST": {"report_key": "taken-items", **RECIPIENT}},
    "report-schedule-detail": {"PATCH": {"report_key": "taken-items", **RECIPIENT}},
    "events-programme-admin-application-stage-review-submit": {"POST": {"scores": {"quality": 4}, "notes": "D07 review"}},
    "admin-machine-use-event": {"PUT": {"event_id": None}},  # null clears the link: no event eligibility to arrange
}
LOAN_CONTEXT = frozenset({"admin-request-event-context", "admin-direct-loan-event-context"})


def ensure_judging(operation, world):
    """D02 seeds a judging world once per (space, actor, event, class) and remembers it in `_SEEDED`, but pytest-django rolls
    each TEST back: the second transport finds the marker and no rows. Drop the stale judging markers and seed again."""
    from apps.events.judging.models_scoring import JudgeAssignment
    if JudgeAssignment.objects.filter(judge_role_assignment__member=world.actor).exists():
        return
    from tests.census.adapters import d02_workflow_worlds as worlds
    from tests.census.adapters.d07_workflow_rows import prepare_family
    for marker in [m for m in worlds._SEEDED if str(m[3]).startswith("apps.events.judging.")]:
        worlds._SEEDED.discard(marker)
    prepare_family(operation, world)


JUDGE_OWN = frozenset({"events-programme-admin-judge-assignments-detail", "events-programme-admin-judge-assignments-score",
                       "events-programme-admin-judge-assignments-rank"})


def facts_for(operation, world):
    if operation.bare_name in JUDGE_OWN or operation.bare_name.startswith("events-programme-admin-pairwise-"):
        ensure_judging(operation, world)
    facts = dict(FACTS.get(operation.bare_name, {}).get(operation.method, {}))
    if operation.bare_name in LOAN_CONTEXT and operation.method in {"PUT", "DELETE"}:
        # Compare-and-swap facts of the CURRENT context: the space's events generation and revision 0 (no row yet).
        world.space.refresh_from_db(fields=["loan_context_generations"])
        facts.update(expected_generation=world.space.loan_context_generations["events"], expected_revision=0)
        if operation.method == "PUT":
            from apps.events.models import Event
            from tests.census.adapters.d07_models import local_row
            facts.update(event_id=local_row(Event, world).pk, participant_registration_id=None)
    if operation.bare_name in {"events-programme-admin-judge-assignments-score", "events-programme-admin-judge-assignments-rank"}:
        from apps.events.judging.models_scoring import JudgeAssignment
        row = JudgeAssignment.objects.filter(judge_role_assignment__member=world.actor).order_by("pk").first()  # the judge's own
        if operation.bare_name.endswith("score"):
            keys = list(row.round.criteria.values_list("key", flat=True))
            facts.update(expected_version=row.version, scores={key: 4 for key in keys or ["quality"]},
                         notes="D07 score", submit=True)
        else:
            from apps.events.judging.models_scoring import JudgeAssignment
            batch = JudgeAssignment.objects.filter(round=row.round, judge_role_assignment_id=row.judge_role_assignment_id,
                                                   batch=row.batch, state="assigned").order_by("pk")
            facts.update(expected_version=row.version, ordered_top3=[item.submission_snapshot_id for item in batch][:3])
    if operation.bare_name.startswith("events-programme-admin-pairwise-"):
        from apps.events.judging.models_definitions import JudgingRound
        from apps.events.judging.models_pairwise import JudgePairwiseCursor
        round_ = JudgingRound.objects.filter(mode="pairwise").order_by("pk").last()
        cursor = JudgePairwiseCursor.objects.filter(round=round_, judge_id__in=[
            j.pk for j in world.objects.get("judges", []) if j.member_id == world.actor.pk] or [0]).first()
        facts["expected_version"] = cursor.version if cursor else 0
    if operation.bare_name.startswith("events-programme-admin-pairwise-"):
        from apps.events.contributions.models_roles import EventRoleAssignment
        from apps.events.judging.models_definitions import JudgingRound
        from apps.events.judging.models_pairwise import JudgePairwiseCursor
        round_ = JudgingRound.objects.filter(mode="pairwise").order_by("pk").last()
        cursor = JudgePairwiseCursor.objects.filter(
            round=round_, judge_id__in=EventRoleAssignment.objects.filter(member=world.actor).values("pk")).first()
        if operation.bare_name.endswith("compare") and cursor.previous_id is None:
            # A comparison needs a project before and one now: show the next project once (the judge's own command).
            from tests.census.adapters.d02_workflow_worlds import envelope
            from apps.events.judging import pairwise_workflow
            from apps.tenant_migration.gate_runtime import boundary_tenant_write
            with boundary_tenant_write(world.space.pk):
                pairwise_workflow.next_project(round_.event_id, round_.pk, actor=world.actor, data=envelope(cursor.version))
            cursor.refresh_from_db()
        if operation.bare_name.endswith("compare"):
            facts["outcome"] = "current"
        facts["expected_version"] = cursor.version if cursor else 0
    return facts

# The URL names of lane D's operations (the coverage guard list of round 14), selectable with `-m r14d_lane`.
LANE_NAMES = frozenset({
    "admin-direct-loan-event-context", "admin-request-event-context", "admin-machine-use-event", "admin-saved-view-detail",
    "admin-saved-views", "events-programme-admin-application-stage-my-reviews",
    "events-programme-admin-application-stage-review-submit", "events-programme-admin-assets-download",
    "events-programme-admin-assets-preview", "events-programme-admin-judge-assignments-detail",
    "events-programme-admin-judge-assignments-rank", "events-programme-admin-judge-assignments-score",
    "events-programme-admin-my-application-reviews", "events-programme-admin-pairwise-compare",
    "events-programme-admin-pairwise-next", "events-programme-admin-pairwise-recuse", "events-programme-admin-pairwise-skip",
    "report-schedule-detail", "report-schedule-run-now", "report-schedules", "saved-report-view-detail", "saved-report-views"})
