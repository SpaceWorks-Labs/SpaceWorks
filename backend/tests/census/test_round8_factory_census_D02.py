"""Construction regressions: real writer history and real key guards remain load-bearing."""
import ast
import pytest
from django.db import connection, transaction

from apps.audit.models import AuditLog
from apps.encryption.crypto import PiiKeyUnavailable
from apps.encryption.tenant_preparation import holds_tenant_key, prepare_tenant_key
from tests.census.adapters.d02_construction_keys import construction_keys
from tests.census.adapters.d02_workflow_worlds import staged, submission
from tests.census.fixtures_census_D02 import no_network, replay_world  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_api_contract,
              pytest.mark.area_events, pytest.mark.area_audit]


def test_transactional_encryption_factory_preserves_the_real_atomic_preparation_guard(replay_world):
    world = replay_world
    assert connection.get_autocommit() and not connection.in_atomic_block
    assert holds_tenant_key(world.space.pk) is False
    with construction_keys(world.space):
        assert holds_tenant_key(world.space.pk) is True
    assert holds_tenant_key(world.space.pk) is False
    # No monkeypatch, cleared flag, fake key or marked TestCase block. This is
    # the product's actual guard, even though the key already exists.
    with transaction.atomic():
        with pytest.raises(PiiKeyUnavailable):
            prepare_tenant_key(world.space.pk)


def test_stage_cycle_is_written_published_and_activated_with_immutable_revision_history(replay_world):
    world = replay_world
    staged(world)
    form, assignment, response = (world.objects[key] for key in ("stage_form", "stage_assignment", "response"))
    assert (form.state, assignment.state, response.state) == ("published", "open", "draft")
    assert (assignment.pinned_form_revision_id, response.form_revision_id) == (form.current_revision_id, form.current_revision_id)
    assert (assignment.registration_id, assignment.application_id, assignment.owner_member_id) == (
        world.objects["registration"].pk, world.objects["application"].pk, world.actor.pk)
    assert form.current_revision.schema["form_id"] == str(form.form_id)
    assert AuditLog.objects.filter(makerspace=world.space, action="event.form_revised",
                                    meta__stage_form_id=form.pk).count() == 1
    assert AuditLog.objects.filter(makerspace=world.space, action="event.stage_form.published",
                                    meta__stage_form_id=form.pk).count() == 1
    assert AuditLog.objects.filter(makerspace=world.space, action="event.stage_form.assigned",
                                    target_id=str(assignment.pk)).count() == 1
    from apps.events.staged_forms.work_models import StageActivationJob
    job = StageActivationJob.objects.get(stage_form=form)
    assert (job.state, job.participant_ids, job.cursor, job.actor_id) == (
        "completed", [world.actor.pk], 1, world.actor.pk)
    assert assignment.effective_due_at == job.effective_due_at
    assert AuditLog.objects.filter(makerspace=world.space, action="event.stage_form.activation_requested",
                                    meta__job_id=job.pk).count() == 1


def test_submission_pointer_comes_from_submit_and_eligible_triage_services(replay_world):
    world = replay_world
    submission(world)
    project, snapshot = world.objects["submission"], world.objects["snapshot"]
    assert (project.current_snapshot_id, snapshot.submission_id, snapshot.submitted_by_id) == (
        snapshot.pk, project.pk, world.actor.pk)
    assert (project.state, project.triage, snapshot.sequence) == ("submitted", "eligible", 1)
    assert snapshot.project["title"] == "D02 project"
    assert snapshot.sealed_member_ids == [world.actor.pk]
    assert AuditLog.objects.filter(makerspace=world.space, target_id=str(project.pk),
                                    action="event.submission_submit").count() == 1
    assert AuditLog.objects.filter(makerspace=world.space, target_id=str(project.pk),
                                    action="event.submission_triaged").count() == 1


def test_declaration_discovery_honors_nearest_literal_http_method_restriction():
    from tests.census.routes_census_D02 import allowed_methods, declarations
    from tests.census.source_census_D02 import index
    owners = {
        "apps.events.contributions.views_admin.PostingDetailView",
        "apps.events.contributions.views_admin.RoleDetailView",
        "apps.events.contributions.views_admin.ShiftDetailView",
        "apps.events.mentoring.views_configuration.HelpTypeDetailView",
        "apps.events.mentoring.views_operations.RoundDetailView",
    }
    keys = {row.key for row in declarations()}
    for owner in owners:
        assert allowed_methods(index(), owner) == {"get", "patch", "head", "options"}
        assert owner + ":POST" not in keys
        assert owner + ":PATCH" in keys
    # Prove the guard would re-enroll inherited POST if its restriction changes.
    source = index()
    owner = "apps.events.contributions.views_admin.RoleDetailView"
    original = source.symbols[owner]
    replacement = ast.parse(ast.unparse(original)).body[0]
    replacement.body = [node for node in replacement.body if not (
        isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "http_method_names" for t in node.targets))]
    source.symbols[owner] = replacement
    try:
        assert "post" in allowed_methods(source, owner)
    finally:
        source.symbols[owner] = original


def test_child_version_uses_the_named_aggregate_even_when_other_models_share_its_pk(monkeypatch):
    from types import SimpleNamespace
    from tests.census.adapters import d02_bindings
    from tests.census.adapters.d02_versions import bound_aggregate

    class Row:
        def __init__(self, label, version):
            self.pk, self.version, self._meta = 1, version, SimpleNamespace(label=label)
            self.refreshed = False

        def refresh_from_db(self):
            self.refreshed = True

    child, other = Row("events.Child", 7), Row("events.Other", 7)
    event = Row("events.Event", 99)
    operation = SimpleNamespace(callback=SimpleNamespace(cls=object), method="POST", key="child-command")
    world = SimpleNamespace(objects={"event": event, "assignment": child, "other": other})
    monkeypatch.setattr(d02_bindings, "selector_models", lambda *_: {Row})
    assert bound_aggregate(operation, world, {"pk": event.pk, "assignment_id": child.pk}) == 7
    assert child.refreshed and not other.refreshed and not event.refreshed
    # Without the explicit domain alias, equal integers do not establish identity.
    del world.objects["assignment"]
    world.objects["candidate"] = child
    from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter
    with pytest.raises(UnsupportedAdapter, match="multiple addressed versioned aggregates"):
        bound_aggregate(operation, world, {"assignment_id": child.pk})


def test_judging_pointer_cycle_has_three_real_reviews_and_one_published_award(replay_world):
    from apps.events.judging.models_results import ResultPublicationState
    from apps.events.judging.models_scoring import JudgeScore
    from tests.census.adapters.d02_judging_world import judging

    world = replay_world
    judging(world)
    round_, result, award, snapshot = (world.objects[key] for key in ("judging_round", "result", "award", "snapshot"))
    assert round_.state == "finalized"
    assert JudgeScore.objects.filter(assignment__round=round_, submitted_at__isnull=False).count() == 3
    assert round_.assignments.filter(state="scored").count() == 3
    assert (award.result_id, award.prize_id, award.submission_snapshot_id, award.rank) == (
        result.pk, world.objects["prize"].pk, snapshot.pk, 1)
    pointer = ResultPublicationState.objects.get(event=world.objects["event"])
    assert pointer.current_announcement_id == world.objects["announcement"].pk
    assert pointer.current_announcement.result_id == result.pk
    assert len(result.content_sha256) == 64 and int(result.content_sha256, 16) >= 0
    assert AuditLog.objects.filter(makerspace=world.space, action="event.programme.results_finalized", target_id=str(result.pk)).count() == 1
    assert AuditLog.objects.filter(makerspace=world.space, action="event.programme.results_published",
                                    target_id=str(world.objects["announcement"].pk)).count() == 1


def test_public_selector_uses_the_event_token_instead_of_its_primary_key(replay_world):
    from tests.census.adapters.d02_bindings import bindings_for
    from tests.census.input_inventory_census_D09 import operations

    operation = next(op for op in operations() if op.view_key == "apps.events.views_public.PublicEventRegistrationView"
                     and op.method == "POST")
    world = replay_world
    bound = bindings_for(operation, world)
    assert bound["public_token"] == world.objects["event"].public_token
    assert bound["makerspace_slug"] == world.space.slug
    assert str(bound["public_token"]) != str(world.objects["event"].pk)
