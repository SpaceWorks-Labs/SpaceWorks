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
    # 1290 sweep: request one explicit GST reporting period; backend/apps/payments/views_tax.py:148-158
    "billing-tax-gstr1-json": {"month": "2026-01"},
    # The declared page is what `page` answers; without it older clients get a bare list (card_designs/views_library.py).
    "admin-card-design-asset-library": {"page": 1},
    "admin-card-design-holders": {"page": 1},
    "admin-card-templates": {"page": 1},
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
    # 1290 sweep: submit an actual settings change through the optional-field serializers; backend/apps/events/views_participation.py:41-59 and views_ticketing_staff.py:83-99
    "events-programme-admin-participation-settings": {"PATCH": {"crew_signup_open": True}},
    "admin-event-sales-settings": {"PUT": {"max_tickets_per_order": 4}},
    # 1290 sweep: use the feedback editor's question list with a supported question type; backend/apps/events/serializers_feedback.py:17-27 and feedback_validation.py:19-28
    "admin-event-feedback-survey": {"PUT": {"title": "D07 workshop feedback", "questions": [
        {"id": "experience", "type": "short_text", "label": "How was it?", "required": False, "options": []},
    ]}},
    # 1290 sweep: let the badge normalizer position a valid selected field; backend/apps/events/badge_templates.py:70-99
    "admin-event-badge-template": {"PUT": {"version": 1, "fields": ["name"]}},
}
LOAN_CONTEXT = frozenset({"admin-request-event-context", "admin-direct-loan-event-context"})
SHORTLIST_CONTROLS = frozenset({
    "events-programme-admin-submission-stage-shortlist-apply",
    "events-programme-admin-submission-stage-shortlist-preview",
})


def shortlist_facts(operation, world):
    # 1290 sweep: select a real eligible submission and use the live preview fingerprint for apply; backend/apps/events/submissions/stage_shortlists.py:41-108
    from uuid import uuid4
    from apps.events.submissions import stage_shortlists
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d02_family_c import shortlist_world

    with boundary_tenant_write(world.space.pk):
        shortlist_world(world, operation, world.actor)
        values = {"selection": "manual", "submission_ids": [world.objects["submission"].pk]}
        if operation.bare_name.endswith("-preview"):
            return values
        plan = stage_shortlists.preview(actor=world.actor, event_id=world.objects["event"].pk,
                                        stage_id=world.objects["stage"].pk, values=values)
        assert [entry["submission_id"] for entry in plan["entries"]] == values["submission_ids"]
        return {**values, "operation_id": str(uuid4()), "fingerprint": plan["fingerprint"]}


def bulk_certificate_facts(world):
    # 1290 sweep: confirm one attended local registration at the current event version; backend/apps/events/certificates/batches.py:39-70 and subjects.py:33-46
    from uuid import uuid4
    from apps.events.models import Event
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_models import local_row
    from tests.events.checkin_helpers import make_member, register

    event = local_row(Event, world)
    with boundary_tenant_write(world.space.pk):
        member = make_member(world.space, username="d07-certificate-attendee")
        registration = register(event, member, status="attended")
    event.refresh_from_db()
    return {"operation_id": str(uuid4()), "expected_version": event.version, "confirmed_count": 1,
            "publish_event_details": False,
            "subjects": [{"subject_kind": "registration", "subject_id": registration.pk, "kind": "attendance"}]}


def event_with_room_facts(world):
    # 1290 sweep: create a draft alongside a house booking in a local room on an open date; backend/apps/events/views_event_with_room.py:78-90 and venue_step.py:57-69
    from datetime import timedelta
    from django.utils import timezone
    from apps.bookings.models import BookableSpace
    from tests.census.adapters.d07_models import local_row

    room = local_row(BookableSpace, world)
    start = (timezone.now() + timedelta(days=9)).replace(hour=12, minute=0, second=0, microsecond=0)
    return {"event": {"title": "D07 workshop with room", "starts_at": start.isoformat(),
                      "ends_at": (start + timedelta(hours=1)).isoformat(), "location": room.name},
            "room": {"mode": "house", "space_id": room.pk}}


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
                       "events-programme-admin-judge-assignments-rank",
                       "events-programme-admin-judge-assignments-recuse", "events-programme-admin-judge-assignments-skip"})


def facts_for(operation, world):
    if operation.bare_name in JUDGE_OWN or operation.bare_name.startswith("events-programme-admin-pairwise-"):
        ensure_judging(operation, world)
    facts = dict(FACTS.get(operation.bare_name, {}).get(operation.method, {}))
    # 1290 sweep: actually toggle a reviewed switch so the writer must check delegation; backend/apps/events/report_switches.py:17-18,47-51
    if (operation.bare_name, operation.method) == ("admin-event-report-switches", "PATCH"):
        key = "reports.event_pdf"
        return {"switches": {key: key not in (world.space.enabled_features or ())}}
    if operation.bare_name in SHORTLIST_CONTROLS:
        return shortlist_facts(operation, world)
    if operation.bare_name == "events-programme-admin-certificates-bulk":
        return bulk_certificate_facts(world)
    if operation.bare_name == "admin-event-create-with-room":
        return event_with_room_facts(world)
    # 1290 sweep: use the built signup or prize's current version and command facts; backend/apps/events/contributions/attendance_workflow.py:37-39,82-86 and backend/apps/events/judging/views_sponsors.py:69-75
    from tests.census.adapters.d07_workflow_rows import SHIFT_ATTENDANCE
    if operation.bare_name in SHIFT_ATTENDANCE:
        facts["expected_version"] = world.objects["signup"].version
        if operation.bare_name.endswith("adjust-hours"):
            facts.update(minutes=5, reason="Confirmed against the duty roster")
    if operation.bare_name == "events-programme-admin-sponsors-prizes-propose":
        facts.update(expected_version=world.objects["prize"].version, snapshot_id=world.objects["snapshot"].pk)
    if operation.bare_name in {"admin-event-website-assets", "admin-series-website-assets"} and operation.method == "POST":
        # 1290 sweep: upload a decodable image through the same multipart and WebP validation as clients; backend/apps/events/views_website_admin.py:101-118
        from django.core.files.uploadedfile import SimpleUploadedFile
        from tests.census.adapters.d07_state_builders import png_bytes

        facts.update(file=SimpleUploadedFile("d07-event.png", png_bytes(), content_type="image/png"),
                     alt_text="D07 workshop image")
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
