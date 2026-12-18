"""Off/on restoration for the three new state families, retaining rows and audit."""
import pytest
from django.core.cache import cache
from rest_framework.exceptions import APIException

from apps.hardware_requests.exceptions import workflow_exception_handler
from apps.events.hackathons import admission_stages
from apps.events.mentoring import round_workflow
from tests.census.event_support_census_D10 import command, world
from tests.census.support_census_D10 import snapshot
from tests.census.test_generated_event_rounds_census_D10 import mentor_at
from tests.census.test_generated_event_crew_census_D10 import crew_world, incoming, invoke
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
FEATURES = {"stage": "events.application_stages", "mentor": "events.mentor_rounds", "crew": "events.crew"}


@pytest.mark.parametrize("family", FEATURES)
@pytest.mark.parametrize("kind", ["module", "feature"])
def test_family_switch_off_preserves_rows_and_on_resumes_the_same_state_machine(family, kind):
    w = crew_world() if family == "crew" else world()
    row = incoming(w, "applied") if family == "crew" else mentor_at(w, "draft") if family == "mentor" else w.stage
    operation = command(row.version, state="open")
    def change():
        if family == "stage":
            return admission_stages.update(event_id=w.event.pk, stage_id=row.pk, actor=w.actor, data=operation)
        if family == "mentor":
            return round_workflow.transition(event_id=w.event.pk, round_id=row.pk, actor=w.actor,
                                             payload=operation, action="open").row
        return invoke(w, row, "approve")
    field = "enabled_modules" if kind == "module" else "enabled_features"
    key = "events" if kind == "module" else FEATURES[family]
    original = list(getattr(w.space, field))
    setattr(w.space, field, [value for value in original if value != key])
    w.space.save(update_fields=[field])
    cache.clear()
    before = snapshot()
    try:
        with pytest.raises(APIException) as failure:
            change()
        hidden = kind == "feature" and family in {"stage", "crew"}
        code = "not_found" if hidden else kind + "_disabled"
        assert response_pair(workflow_exception_handler(failure.value, {})) == (404, code)
        if hidden:
            assert failure.value.detail == {"code": "not_found", "detail": "Not found.", "fields": {}}
        else:
            assert failure.value.detail == {"code": code, kind: key, "detail": f"{key} is turned off for this makerspace."}
        assert snapshot() == before
    finally:
        setattr(w.space, field, original)
        w.space.save(update_fields=[field])
        cache.clear()
    resumed = change()
    assert (resumed.pk, resumed.state, resumed.version) == (
        row.pk, {"stage": "open", "mentor": "live", "crew": "approved"}[family], row.version + 1)


@pytest.mark.parametrize("module", ["payments", "request_workflow"])
def test_free_crew_place_does_not_depend_on_online_payments_or_hardware_loans(module):
    from apps.payments.models import Payment
    w = crew_world()
    row = incoming(w, "applied")
    original = list(w.space.enabled_modules)
    w.space.enabled_modules = [value for value in original if value != module]
    w.space.save(update_fields=["enabled_modules"])
    cache.clear()
    payments = Payment.objects.count()
    try:
        result = invoke(w, row, "approve")
        assert (result.pk, result.state, result.registration.is_crew, result.registration.quoted_amount) == (
            row.pk, "approved", True, 0)
        assert Payment.objects.count() == payments
    finally:
        w.space.enabled_modules = original
        w.space.save(update_fields=["enabled_modules"])
        cache.clear()
