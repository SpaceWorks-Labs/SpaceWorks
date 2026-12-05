"""Subject builders for lane D (events, operations), the round-13 pattern (`d07_subject_builders_r13`).

Every subject is made by the writer production uses and belongs to the control actor (the Space Manager, `kinds_r14d.OWNER_SLUG`):
saved views through their serializers, a report schedule through `ReportScheduleSerializer`, a request / direct loan through the
same constructors the other census worlds use. One row per family is cached in `world.objects` under a `d07_r14d:` key, so
every role probe addresses the same subject; the HTTP control runs in a rolled-back savepoint.
"""


def _cached(world, key, make):
    row = world.objects.get(key)
    if row is None:
        from apps.tenant_migration.gate_runtime import boundary_tenant_write
        with boundary_tenant_write(world.space.pk):
            row = make()
        world.objects[key] = row
    return row


def saved_view(operation, world):
    """A private `members` staff-list view owned by the actor: the detail routes' row and the list's result witness."""
    name = operation.bare_name
    if name not in {"admin-saved-view-detail", "admin-saved-views"} or (name == "admin-saved-views" and operation.method != "GET"):
        return {}
    from apps.operations.serializers_saved_views import SavedViewSerializer

    def make():
        serializer = SavedViewSerializer(data={"name": "D07 members view", "entity": "members", "state": {}, "shared": False})
        serializer.is_valid(raise_exception=True)
        return serializer.save(makerspace=world.space, owner=world.actor)
    row = _cached(world, "d07_r14d:saved_view", make)
    return {"pk": row.pk} if name == "admin-saved-view-detail" else {}


def saved_report_view(operation, world):
    """A private saved report view (`taken-items`) owned by the actor, created exactly as the POST does."""
    name = operation.bare_name
    if name not in {"saved-report-view-detail", "saved-report-views"} or (name == "saved-report-views" and operation.method != "GET"):
        return {}
    from apps.operations.serializers_report_views import SavedReportViewSerializer
    from tests.census.adapters.d07_route_inputs_r14d import REPORT_STATE

    def make():
        serializer = SavedReportViewSerializer(data={"name": "D07 report view", "state": REPORT_STATE, "shared": False})
        serializer.is_valid(raise_exception=True)
        return serializer.save(makerspace=world.space, owner=world.actor, entity="report")
    row = _cached(world, "d07_r14d:report_view", make)
    return {"pk": row.pk} if name == "saved-report-view-detail" else {}


SCHEDULE_ROUTES = frozenset({"report-schedule-detail", "report-schedule-run-now", "report-schedules"})


def report_schedule(operation, world):
    """A weekly `taken-items` schedule created by the actor through the serializer the create view uses."""
    name = operation.bare_name
    if name not in SCHEDULE_ROUTES or (name == "report-schedules" and operation.method != "GET"):
        return {}
    from datetime import timedelta
    from types import SimpleNamespace
    from django.utils import timezone
    from apps.operations.serializers_report_schedules import ReportScheduleSerializer

    def make():
        context = {"request": SimpleNamespace(user=world.actor), "makerspace": world.space}
        serializer = ReportScheduleSerializer(data={
            "report_key": "taken-items", "cadence": "weekly", "format": "csv",
            "recipient_emails": ["census-recipient@example.com"],
            "next_run_at": (timezone.now() + timedelta(days=1)).isoformat()}, context=context)
        serializer.is_valid(raise_exception=True)
        return serializer.save(makerspace=world.space, created_by=world.actor)
    row = _cached(world, "d07_r14d:report_schedule", make)
    return {"pk": row.pk} if name != "report-schedules" else {}


def loan_context(operation, world):
    """The request (or the admin-direct loan) a staff event context is linked to; the path takes its id."""
    name = operation.bare_name
    if name not in {"admin-request-event-context", "admin-direct-loan-event-context"}:
        return {}
    from apps.hardware_requests.models import HardwareRequest, PublicToolLoan

    def make():
        request = HardwareRequest.objects.create(makerspace=world.space, requester=world.actor,
                                                 requester_username=world.actor.username, status="accepted")
        if name == "admin-direct-loan-event-context":
            PublicToolLoan.objects.create(makerspace=world.space, request=request, requester=world.actor,
                target_type="direct", target_id=request.pk, target_label="D07 r14d loan", source="admin_direct")
        return request
    request = _cached(world, "d07_r14d:" + name, make)
    if name == "admin-request-event-context":
        return {"request_id": request.pk}
    return {"loan_id": request.public_tool_loan.pk}


def machine_use_subject(operation, world):
    """`<str:kind>/<int:pk>`: a machine SESSION of the space (a kind the view resolves in the actor's own tenant)."""
    if operation.bare_name != "admin-machine-use-event":
        return {}
    from apps.machines.models import MachineSession
    from tests.census.adapters.d07_models import local_row
    return {"kind": "session", "pk": local_row(MachineSession, world).pk}


STAGE_ROUTES = frozenset({"events-programme-admin-application-stage-my-reviews",
                          "events-programme-admin-application-stage-review-submit",
                          "events-programme-admin-my-application-reviews"})


def review_panel(operation, world):
    """An OPEN review stage on a published event whose panel holds the actor, with one assigned application (a reviewer's
    workspace). Built with the models the A4 route tests use (`AdmissionStageReviewer`, `AdmissionStageAssignment`)."""
    if operation.bare_name not in STAGE_ROUTES:
        return {}
    from apps.events.models import Event, HackathonApplication
    from apps.events.hackathons.admission_stage_models import AdmissionStage, AdmissionStageAssignment, AdmissionStageReviewer
    from tests.census.adapters.d07_models import local_row
    from tests.organizations.test_org_authority import make_user

    def make():
        event = world.objects.get("event") or local_row(Event, world)
        Event.objects.filter(pk=event.pk).update(status="published")
        stage = AdmissionStage.objects.filter(event=event).first() or AdmissionStage.objects.create(
            event=event, position=1, name="D07 review")
        AdmissionStage.objects.filter(pk=stage.pk).update(state="open", opens_at=None, closes_at=None,
                                                          criteria=[{"key": "quality", "label": "Quality"}])
        AdmissionStageReviewer.objects.get_or_create(stage=stage, reviewer=world.actor, defaults={"added_by": world.actor})
        applicant = make_user("d07-r14d-applicant")
        application = HackathonApplication.objects.create(event=event, member=applicant)
        row = AdmissionStageAssignment.objects.create(stage=stage, application=application, reviewer=world.actor,
                                                      plan_fingerprint="a" * 64)
        return row
    row = _cached(world, "d07_r14d:review_panel", make)
    if operation.bare_name == "events-programme-admin-my-application-reviews":
        return {}
    wanted = {"pk": row.stage.event_id, "stage_id": row.stage_id, "assignment_id": row.pk}
    from tests.census.inventory_census_D07 import PARAM
    names = {name for _converter, name in PARAM.findall(operation.path)}
    return {key: value for key, value in wanted.items() if key in names}


JUDGE_ROUTES = frozenset({"events-programme-admin-judge-assignments-detail", "events-programme-admin-judge-assignments-score",
                          "events-programme-admin-judge-assignments-rank"})
PAIRWISE_ROUTES = frozenset({"events-programme-admin-pairwise-next", "events-programme-admin-pairwise-compare",
                             "events-programme-admin-pairwise-skip", "events-programme-admin-pairwise-recuse"})


def judge_subject(operation, world):
    """The judge's OWN assignment / pairwise round, found by its judge (the actor): D02's `judging(as_judge=True)` wrote it.
    A second transport test reuses the committed rows but not the first test's in-memory world, so the DB is the source."""
    name = operation.bare_name
    if name in JUDGE_ROUTES:
        from apps.events.judging.models_scoring import JudgeAssignment
        row = JudgeAssignment.objects.filter(judge_role_assignment__member=world.actor).order_by("pk").first()
        return {} if row is None else {"pk": row.event_id, "assignment_id": row.pk}
    if name in PAIRWISE_ROUTES:
        from apps.events.judging.models_definitions import JudgingRound
        row = JudgingRound.objects.filter(mode="pairwise").order_by("pk").last()
        return {} if row is None else {"pk": row.event_id, "round_id": row.pk}
    return {}


READY_BYTES = b"%PDF-d07-retained-original"  # what the matrix's storage double streams (`test_role_matrix`)


def ready_asset(operation, world):
    """The team's submission asset made READY: a 409 asset_not_ready is a state, not a role verdict. The bytes are served by
    the matrix's storage double; the row carries the facts the read policy checks (state, scan, size, mime)."""
    if operation.bare_name not in {"events-programme-admin-assets-download", "events-programme-admin-assets-preview"}:
        return {}
    from hashlib import sha256
    from django.utils import timezone
    from apps.events.submissions.models_assets import SubmissionAsset
    from tests.census.adapters.d07_models import local_row

    def make():
        row = local_row(SubmissionAsset, world)
        SubmissionAsset.objects.filter(pk=row.pk).update(
            state="ready", ready_at=timezone.now(), scan_status="clean", sha256=sha256(READY_BYTES).hexdigest(),
            actual_bytes=len(READY_BYTES), charged_bytes=len(READY_BYTES), canonical_mime="application/pdf",
            expires_at=None, expired_at=None)
        return SubmissionAsset.objects.get(pk=row.pk)
    row = _cached(world, "d07_r14d:ready_asset", make)
    return {"pk": row.event_id, "asset_id": row.pk}


BUILDERS = (judge_subject, ready_asset, review_panel, saved_view, saved_report_view, report_schedule, loan_context, machine_use_subject)
