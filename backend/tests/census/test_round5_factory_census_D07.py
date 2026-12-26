"""Regressions for the executed r4 clusters; no coverage debt is an xfail."""
import ast
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.apps import apps
from rest_framework.exceptions import ErrorDetail

from tests.census.adapters.d07_factory import from_objects, prepare
from tests.census.adapters.d07_models import local_row, selector_models
from tests.census.adapters.d07_source import consumes_body
from tests.census.defects_census_D07 import (
    DEFECTS, ConsumableConcealmentDefect, OperatorConcealmentDefect,
    consumable_refusals, operator_refusals,
)
from tests.census.inventory_census_D07 import operations
from tests.census.test_objects_census_D07 import object_world

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy]


def world_for(fixture):
    return from_objects(fixture.home, fixture.actor,
                        fixture.rows[fixture.home.pk], fixture.clients)


@pytest.mark.parametrize("label,field", [
    ("events.EventBroadcast", "statuses"),
    ("bookings.BookingBroadcast", "statuses"),
    ("devices.AdapterBinding", "capabilities"),
])
def test_json_model_fixtures_use_real_vocabularies_and_full_model_validation(label, field, object_world):
    from tests.census.adapters.d07_json import json_values

    world = world_for(object_world)
    model = apps.get_model(label)
    row = local_row(model, world)
    # queued_at/completed_at are null=True without blank=True on the abstract campaign model;
    # they are legitimately unset on a draft, so only those unset timestamps are excluded.
    row.full_clean(exclude=[f.name for f in model._meta.concrete_fields
                            if f.null and not f.blank and getattr(row, f.attname) is None])
    assert getattr(row, field) == json_values(model, world)[field]
    assert len(getattr(row, field)) == 1
    assert model._default_manager.filter(pk=row.pk).values_list(field, flat=True).get() == getattr(row, field)


def test_derived_registration_indexes_are_populated_by_the_model_save(object_world):
    model = apps.get_model("events.EventRegistration")
    row = local_row(model, world_for(object_world))
    row.full_clean()
    stored = model.objects.get(pk=row.pk)
    assert stored.email == row.email
    assert stored.event_id == row.event_id
    assert stored.email_exact_hash == row.email_exact_hash
    assert stored.email_hash_generation_id == row.email_hash_generation_id


def test_negated_enum_constraint_chooses_a_real_issue_outcome(object_world):
    model = apps.get_model("bookings.BookingIssue")
    row = local_row(model, world_for(object_world))
    row.full_clean()
    choices = [value for value, _label in model._meta.get_field("outcome").flatchoices if value != "all_good"]
    assert row.outcome == choices[0]


def test_empty_declared_json_defaults_do_not_invent_private_profile_facts(object_world):
    from django.core.exceptions import ValidationError
    from tests.census.adapters.d07_validation import DEFAULT_DISPOSITIONS, validate_fixture

    model = apps.get_model("events.HackathonTeam")
    row = local_row(model, world_for(object_world))
    assert row.skills == []
    assert row.public_profile_refs == []
    assert validate_fixture(row) == ("skills", "public_profile_refs")
    # R2 (decision 619 R3 note): the workflow-output dispositions are reviewed siblings, not defaults;
    # validate_fixture() above ran WITHOUT workflow_output, so only the declared-empty default applied.
    assert set(DEFAULT_DISPOSITIONS) == {"declared_empty_json_default", "workflow_nullable_slot", "workflow_no_reminders"}
    assert all(DEFAULT_DISPOSITIONS.values())
    duplicate = model(event=row.event, leader=row.leader, name=row.name, normalized_name=row.normalized_name)
    with pytest.raises(ValidationError) as caught:
        validate_fixture(duplicate)
    error = caught.value.error_dict["__all__"][0]
    assert error.code is None
    assert error.message == 'Constraint “ha_active_team_name_unique” is violated.'


def test_inactive_helper_body_branches_are_not_request_reads():
    from apps.admin_api.views_machine_jobs import _JobAction

    # No shipped view calls `job()` without a serializer since QueueNowView gained its optional body, so the
    # dead `if serializer is not None:` branch is shown on a subclass that does.
    def post(self, request, pk):
        row, _data = self.job(request, pk)
        return row

    bodyless = type("BodylessJobView", (_JobAction,), {"post": post})
    assert consumes_body(bodyless.post, bodyless) is False


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_optional_body_prepares_with_its_fields(transport, object_world):
    from apps.admin_api.views_machine_jobs import QueueNowView

    op = next(op for op in operations() if op.cls is QueueNowView and op.method == "POST")
    command = prepare(op, world_for(object_world), transport=transport)
    assert command.input_kind == "fields"
    assert set(command.body) <= {"free_reason"}


def test_class_controlled_request_read_is_not_confused_with_a_bodyless_subclass():
    from apps.maintenance.repairs.views_issues import IssueStartView, IssueTriageView, _StepView

    # IssueStartView used to be `step_view(..., None, ...)`; it now carries EmptyActionSerializer, which validates
    # `request.data` to reject unexpected fields, so it genuinely reads the body and the classifier is right to say so.
    # The bodyless case this test protects is a subclass whose class attribute is None: the shared handler's
    # `if self.body is not None:` branch is then statically dead and must not count as a request read.
    bodyless = type("BodylessStepView", (_StepView,), {"body": None, "act": staticmethod(lambda r, i, d: None)})
    assert consumes_body(bodyless.post, bodyless) is False
    assert consumes_body(IssueStartView.post, IssueStartView) is True
    assert consumes_body(IssueTriageView.post, IssueTriageView) is True


def test_selector_lookup_tables_preserve_the_concrete_model_on_patch():
    from apps.events.judging.models_definitions import HackathonPrize, HackathonTrack, JudgingRound
    from apps.events.judging.views_definitions import PrizeDetail, TrackDetail, RoundDetail

    for view, selector, model in ((PrizeDetail, "prize_id", HackathonPrize),
                                  (TrackDetail, "track_id", HackathonTrack),
                                  (RoundDetail, "round_id", JudgingRound)):
        assert selector_models(view.patch, selector, view) == frozenset({model})


def test_scalar_operator_validation_error_is_a_narrow_confirmed_product_pin():
    op = SimpleNamespace(bare_name="admin-machine-operator-detail", method="PATCH")
    missing = SimpleNamespace(status_code=404, data={"detail": "missing", "code": "not_found"})
    foreign = SimpleNamespace(status_code=400, data={"user": ErrorDetail("User is not an active makerspace member.", code="invalid")})
    with pytest.raises(OperatorConcealmentDefect):
        with operator_refusals(op, "user_pk", [foreign, missing]):
            raise AssertionError("foreign must be 404/not_found")


@pytest.mark.parametrize("status", [400, 500])
def test_consumable_pin_cannot_hide_unrelated_shapes_or_server_errors(status):
    op = SimpleNamespace(bare_name="admin-machine-consumable-detail", method="DELETE")
    response = SimpleNamespace(status_code=status, data=[ErrorDetail("Different validation error", code="invalid")])
    with pytest.raises(AssertionError) as caught:
        with consumable_refusals(op, "cid", [response, response]):
            raise AssertionError("unexpected response")
    assert type(caught.value) is AssertionError


def test_consumable_pin_recognizes_only_the_executed_identical_invalid_pair():
    op = SimpleNamespace(bare_name="admin-machine-consumable-detail", method="DELETE")
    response = SimpleNamespace(status_code=400, data=[ErrorDetail("Consumable is not linked to this machine.", code="invalid")])
    with pytest.raises(ConsumableConcealmentDefect):
        with consumable_refusals(op, "cid", [response, response]):
            raise AssertionError("both responses must be 404/not_found")


def test_every_owned_xfail_has_a_confirmed_product_id_source_fix_and_narrow_exception():
    root = Path(__file__).parent
    paths = sorted(root.glob("*census_D07.py")) + sorted((root / "adapters").glob("d07_*.py"))
    found = set()
    for path in paths:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute) or node.func.attr != "xfail":
                continue
            keywords = {item.arg: item.value for item in node.keywords}
            assert ast.literal_eval(keywords["strict"]) is True, (path, node.lineno)
            assert "raises" in keywords, (path, node.lineno, "Fixture/write/coverage failures cannot xfail")
            reason = ast.literal_eval(keywords["reason"])
            identifier = reason.split(":", 1)[0]
            assert re.fullmatch(r"CENSUS-D07-\d+", identifier), (path, node.lineno)
            assert identifier in DEFECTS, (path, node.lineno, "Unconfirmed product pin")
            evidence = DEFECTS[identifier]
            source, line = evidence["source"].rsplit(":", 1)
            assert (root.parents[1] / source).is_file()
            assert int(line) > 0 and evidence["fix"].strip()
            found.add(identifier)
    assert found == set(DEFECTS)
