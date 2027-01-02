"""D07 construction through existing writers/builders; never fabricated secrets or snapshots."""
PROGRAMME = frozenset({
    "events.HackathonConfig", "events.HackathonApplication", "events.HackathonTeam",
    "events.HackathonTeamMember", "events.EventStageForm", "events.EventFormRevision",
    "events.StageFormAssignment", "events.StageFormResponse",
})

JUDGING = frozenset({"events.EventResultRevision", "events.EventResultRound", "events.EventAward"})

ALIASES = {
    "event": "events.Event", "series": "events.EventSeries", "product": "inventory.InventoryProduct",
    "asset": "inventory.InventoryAsset", "category": "inventory.Category", "box": "boxes.Box",
    "payment": "payments.Payment", "booking": "bookings.Booking", "space": "bookings.BookableSpace",
    "machine": "machines.Machine", "machine_type": "machines.MachineType", "loan": "hardware_requests.DirectLoan",
}


def named_objects(rows):
    """The same explicit aggregate aliases used by D02, only when unambiguous."""
    result = {}
    for name, label in ALIASES.items():
        matches = {row.pk: row for row in rows.values() if getattr(getattr(row, "_meta", None), "label", None) == label}
        if name not in rows and len(matches) == 1:
            result[name] = next(iter(matches.values()))
    return result


def programme_rows(world, participant=True):
    from types import SimpleNamespace
    from apps.events.models import Event
    from apps.makerspaces.models import MakerspaceMembership
    from tests.census.adapters.d07_models import local_row
    from tests.census.adapters.d02_programme_world import seed_programme
    from tests.census.adapters.d02_workflow_worlds import staged
    from tests.events.checkin_helpers import register

    if "d07_programme" not in world.objects:
        event = local_row(Event, world)
        role = world.space.roles.get(slug="member")
        MakerspaceMembership.objects.get_or_create(makerspace=world.space, user=world.actor,
            defaults={"role": role.legacy_role or "custom", "assigned_role": role, "status": "active"})
        if not participant:
            # An admission-owner family (the applicant's own application routes) starts from a programme config and NO
            # participant: the route's writer makes the draft/submitted application (D02's `admission_owner` world).
            rows = {"event": event}
            from django.utils import timezone
            actor = world.actor  # the applicant needs the contacts the ordinary application writer requires (D02 dispatch.seeded_world)
            if not (actor.email and actor.phone):
                actor.email, actor.phone = actor.email or "d02-manager@example.test", actor.phone or "+919876543210"
                actor.display_name = actor.display_name or "D02 Maker"
                stamp = actor.email_verified_at or timezone.now()
                actor.save(update_fields=["email", "phone", "display_name"])
                actor.email_verified_at = stamp  # a new address clears its stamp, so the stamp is saved after it
                actor.save(update_fields=["email_verified_at"])
            seed_programme(rows, event, world.actor, None, participant=False, workflow=True)
            world.objects.update(rows)
            world.objects.update({row._meta.label: row for row in rows.values() if hasattr(row, "_meta")})
            world.objects["d07_programme"] = event
            return world.objects
        # D02's dispatch may already have registered this actor in this very event; a second
        # register() would collide on uniq_event_registration_email_hash, so reuse that row.
        # An admission world holds its APPLICANT's registration under the same key; only this
        # actor's own registration may seed the actor's application (identity trigger 0044:1357).
        held = world.objects.get("registration")
        registration = held if (getattr(held, "event_id", None) == event.pk
                                and getattr(held, "member_id", None) == world.actor.pk) else None
        registration = registration or event.registrations.filter(member=world.actor).first() or register(
            event, world.actor)
        rows = {"event": event, "registration": registration}
        # D02 dispatch may already have built the stage form (fixed slug); carry it over so staged()
        # sees it instead of configuring a second one.
        rows.update({k: world.objects[k] for k in ("stage_form", "stage_assignment", "response", "form_revision")
                     if k in world.objects})
        # Config's writer also installs the default submission stage. Explicit
        # catch-up in staged() admits this already-registered participant; a
        # normal sweep deliberately cannot activate pre-publication triggers.
        seed_programme(rows, event, world.actor, registration, workflow=True)
        staged(SimpleNamespace(objects=rows, actor=world.actor))
        form = rows["stage_form"]
        rows["form_revision"] = form.current_revision
        rows["team_member"] = rows["hackathon_team"].memberships.get(member=world.actor)
        world.objects.update(rows)
        world.objects.update({row._meta.label: row for row in rows.values()})
        world.objects["d07_programme"] = event
    return world.objects


FAMILIES = ("apps.events.staged_forms.", "apps.events.submissions.", "apps.events.judging.",
            "apps.events.contributions.", "apps.events.mentoring.", "apps.events.hackathons.")


ACTIVE_FAMILIES = ("apps.events.mentoring.",)  # D02 activates the event for mentoring only: a duty shift's signup closes once its event runs

# 1290 sweep: set the event window before building staff attendance state; backend/apps/events/contributions/attendance_workflow.py:41-44
SHIFT_ATTENDANCE = frozenset({
    "events-programme-admin-shift-signup-check-out", "events-programme-admin-shift-signup-verify-hours",
    "events-programme-admin-shift-signup-adjust-hours",
})


def activate_event(world):
    """Mentoring and duty families act inside a RUNNING event (D02's `seeded_world(active_event=True)`: now-1h .. now+3h); the D07
    home event starts tomorrow, so an office-hours slot, an on-shift mentor or a duty check-out has no valid time. The window is
    set once, before any participation exists, exactly as D02 does."""
    from datetime import timedelta
    from django.utils import timezone
    from apps.events.models import Event
    from tests.census.adapters.d07_models import local_row
    # 1290 sweep: keep the running dates on this transport's copy of the event; backend/apps/events/contributions/attendance_workflow.py:41-44
    event = Event.objects.get(pk=local_row(Event, world).pk)
    world.objects.update({"event": event, Event._meta.label: event})
    if event.starts_at <= timezone.now():
        return
    event.starts_at, event.ends_at = timezone.now() - timedelta(hours=1), timezone.now() + timedelta(hours=3)
    event.save(update_fields=["starts_at", "ends_at"])


_MARKER_TEST = {}


def _seed_token():
    import os
    return os.environ.get("PYTEST_CURRENT_TEST", "").rsplit(" (", 1)[0]


def _same_world(marker, world):
    event = world.objects.get("event")
    return marker[:3] == (world.space.pk, world.actor.pk, getattr(event, "pk", None))


def _drop_rolled_back_seeds(world, seeded):
    token = _seed_token()
    # Only a marker THIS module recorded for an earlier test can be stale. One D02's own dispatch wrote (never recorded) belongs
    # to a world that may be committed and still live (the D02 factory world): dropping it re-seeds on top of existing rows.
    for marker in [m for m in seeded if _same_world(m, world) and m in _MARKER_TEST and _MARKER_TEST[m] != token]:
        seeded.discard(marker)
        _MARKER_TEST.pop(marker, None)


def forget_seeds(world):
    """A caller rolled its savepoint back: every D02 seed of this world vanished with it."""
    from tests.census.adapters.d02_workflow_worlds import _SEEDED
    for marker in [m for m in _SEEDED if _same_world(m, world)]:
        _SEEDED.discard(marker)
        _MARKER_TEST.pop(marker, None)


def _record_seed_owner(world, seeded):
    token = _seed_token()
    for marker in seeded:
        if _same_world(marker, world):
            _MARKER_TEST.setdefault(marker, token)


def prepare_family(operation, world):
    """Give a programme route the programmed event its view needs, via D02's own state seeds.

    An event-id route whose view loads HackathonConfig (tracks, prizes, results, teams,
    applications...) 404s on a plain event. The real config writer and D02's per-family
    reviewed state (draft/open/closed round, submitted project, staged offer...) are the
    same builders D02 admits, run once through the boundary gate; no row is fabricated.
    """
    cls = getattr(operation, "cls", None)
    owner = cls.__module__ + "." + cls.__qualname__ if cls is not None else ""
    if not owner.startswith(FAMILIES):
        return
    from types import SimpleNamespace
    from tests.census.adapters.d02_workflow_worlds import _SEEDED, for_operation
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    shim = SimpleNamespace(view_key=owner, callback=operation.callback, method=operation.method,
                           path=operation.path, name=operation.name, key=operation.key, cls=cls,
                           bare_name=operation.bare_name)
    # pytest-django rolls every test back, but D02 remembers its seeds in the module-level `_SEEDED`; a marker written by an
    # earlier test (any class sharing this event) would make this test skip the seed and read vanished or half-built rows.
    _drop_rolled_back_seeds(world, _SEEDED)
    with boundary_tenant_write(world.space.pk):
        if owner.startswith(ACTIVE_FAMILIES) or operation.bare_name in SHIFT_ATTENDANCE:
            activate_event(world)
        # D02 keeps non-row working values (judge lists) in its map; D07's retained-row
        # write detector snapshots every world value as an ORM row, so seed a scratch map.
        from tests.census.adapters.serializer_factory_D06 import World
        scratch = World(space=world.space, actor=world.actor, objects=dict(programme_rows(world, participant=".views_application." not in owner)), clients=world.clients)  # family hooks POST through the real API
        # 1290 sweep: rebuild transport-local rows after the previous case rolls back; backend/apps/events/contributions/attendance_workflow.py:25 and backend/apps/events/judging/views_sponsors.py:68-73
        name = operation.bare_name
        required = "signup" if name in SHIFT_ATTENDANCE else (
            "d02h_sponsor" if name == "events-programme-admin-sponsors-prizes-propose" else None)
        if required and required not in scratch.objects:
            _SEEDED.discard((world.space.pk, world.actor.pk, scratch.objects["event"].pk, owner))
        for_operation(shim, scratch)
        world.objects.update({name: row for name, row in scratch.objects.items() if hasattr(row, "_meta")})
        _record_seed_owner(world, _SEEDED)


def constructed_row(model, world):
    label = model._meta.label
    if label == "apiclients.ApiClient":
        from apps.apiclients.scope_registry import PUBLIC_READ
        row, _secret = model.issue(label="D07 role census", makerspace=world.space,
            allowed_origins=["https://example.com"], created_by=world.actor,
            client_type="server", scopes=[PUBLIC_READ])
        return row
    if label in PROGRAMME:
        return programme_rows(world)[label]
    if label == "events.SubmissionAsset":
        # staging/verification keys are writer-owned: reserve the upload through the real workflow.
        from uuid import uuid4
        from apps.events.submissions import asset_workflow
        from apps.events.submissions.models_assets import SubmissionAsset
        rows = programme_rows(world)
        reserved = asset_workflow.initialize_asset(actor=world.actor, event_id=rows["event"].pk,
            team_id=rows["hackathon_team"].pk, operation_id=str(uuid4()), data={
                "filename": "slides.pptx", "bytes": 128, "group": "deck", "subtype": "auto",
                "mime": "application/vnd.openxmlformats-officedocument.presentationml.presentation"})
        return SubmissionAsset.objects.get(pk=reserved["asset_id"])
    if label in {"events.HackathonSubmission", "events.SubmissionSnapshot"}:
        return submission_rows(world)[label]
    if label == "events.EventBroadcast":
        # Routes address a v2 composer draft ("Only a composer draft can be edited/scheduled"); the real
        # composer writer makes it (tests/l2_local/helpers.py::composer), never a sampled legacy row.
        from uuid import uuid4
        from apps.events.programme.broadcast_preview import create_composer
        from apps.tenant_migration.gate_runtime import boundary_tenant_write
        rows = programme_rows(world)
        with boundary_tenant_write(world.space.pk):
            return create_composer(rows["event"], world.actor, {"subject": "Census update",
                "body": "Welcome {{ name }}", "statuses": ["registered"], "attendance": "any",
                "render_schema_version": 2, "design": "classic", "ctas": []}, uuid4())
    if label == "payments.FinanceAttachment":
        from tests.census.adapters.d07_reimbursement_rows import finance_attachment
        return finance_attachment(world)
    from tests.census.adapters.d07_reimbursement_rows import LABELS as REIMBURSEMENT, reimbursement_row
    if label in REIMBURSEMENT:
        return reimbursement_row(model, world)
    if label in JUDGING:
        from tests.census.adapters.d07_judging_rows import judging_rows
        return judging_rows(world)[label]
    from tests.census.adapters.d07_collaborator_rows import LABELS as COLLABORATORS, collaborator_row
    if label in COLLABORATORS:
        return collaborator_row(model, world)
    from tests.census.adapters.d07_display_rows import LABELS as DISPLAYS, display_row
    if label in DISPLAYS:
        return display_row(model, world)
    from tests.census.adapters.d07_invite_rows import invite_row
    if label in {"events.EventStaffGrantInvite", "bookings.BookingSpaceStaffGrantInvite",
                 "makerspaces.MembershipInviteLink"}:
        return invite_row(model, world)
    return None


def submission_rows(world):
    """Save and submit a presentation via the production boundary and writer.

    Text-envelope JSON and all immutable snapshots/receipts are the workflow's
    output. Nothing here fabricates their documents, digests or current pointer.
    """
    from uuid import uuid4
    from apps.events.submissions import workflow
    from apps.events.submissions.models_projects import HackathonSubmission, SubmissionSnapshot
    from apps.events.submissions.models_stages import SubmissionStage

    rows = programme_rows(world)
    if "events.SubmissionSnapshot" not in rows:
        event, team = rows["event"], rows["hackathon_team"]
        from apps.events.submissions import stage_service
        from apps.events.submissions.serializers_stages import StagePlanInput
        stages = list(SubmissionStage.objects.filter(event=event).order_by("position"))
        plan = StagePlanInput(data={"operation_id": str(uuid4()),
            "expected_fingerprint": stage_service.fingerprint(stages), "stages": [{
                "id": stages[0].pk, "name": "Census presentation", "content_mode": "presentation",
                "deadline": event.ends_at.isoformat()}]})
        plan.is_valid(raise_exception=True)
        stage_service.replace(actor=world.actor, event_id=event.pk, data=dict(plan.validated_data))
        stage = SubmissionStage.objects.get(event=event, position=1)
        saved = workflow.command(actor=world.actor, event_id=event.pk, team_id=team.pk,
            operation_id=uuid4(), expected_version=0, action="save", data={"title": "Census project",
                "ai_declaration": {"used": False, "details": ""},
                "reuse_declaration": {"used": False, "details": ""}})
        submitted = workflow.command(actor=world.actor, event_id=event.pk, team_id=team.pk,
            operation_id=uuid4(), expected_version=saved["version"], action="submit", data={"stage_id": stage.pk})
        project = HackathonSubmission.objects.get(pk=submitted["id"])
        snapshot = SubmissionSnapshot.objects.get(pk=submitted["snapshot_id"], submission=project)
        assert (project.state, project.current_snapshot_id) == ("submitted", snapshot.pk)
        rows.update({"events.HackathonSubmission": project, "submission": project,
                     "events.SubmissionSnapshot": snapshot, "snapshot": snapshot,
                     "events.SubmissionStage": stage, "stage": stage})
    return rows


def validate_constructed(row):
    from contextlib import nullcontext
    from tests.census.adapters.d07_validation import validate_fixture
    if getattr(type(row), "pii_document_fields", ()):
        # The normal private-document reader needs actual key preparation even
        # during full_clean. Keep that custody outside the writer's locks.
        from apps.events.submissions.pii import prepare_documents
        event_id = getattr(row, "event_id", None) or row.submission.event_id
        context = prepare_documents(event_id)
    else:
        context = nullcontext()
    with context:
        validate_fixture(row, workflow_output=True)
