"""Finance stage responses admit private reads only for authorized staff."""
import pytest
from django.urls import reverse

from tests.accounts.account_factories import make_staff
from tests.events.checkin_helpers import make_space
from tests.events.staged_forms.conftest import stage_env  # noqa: F401
from tests.events.staged_forms.test_history_projections import submitted
from tests.modules.switch_matrix_object_helpers import client_for, response_pair

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def test_stage_response_finance_detail_admits_only_authorized_staff(stage_env):
    env = stage_env
    _, response = submitted(env)
    url = reverse("admin-event-stage-response-finance-detail", kwargs={
        "pk": env.event.pk, "response_id": response.pk,
    })

    manager_result = client_for(env.manager, env.space, native=False).get(url)
    assert response_pair(manager_result) == (200, None), manager_result.content
    assert manager_result.data["response_id"] == response.pk
    assert manager_result.data["projection"] == "finance"
    assert [(row["id"], row["value"]) for row in manager_result.data["answers"]["answers"]] == [
        ("private", "Finance answer"),
    ]

    machine_manager = make_staff(env.space, username="stage-finance-machine-manager", role_slug="machine_manager")
    local_result = client_for(machine_manager, env.space, native=False).get(url)
    assert response_pair(local_result) == (403, "finance_required"), local_result.content

    other_space = make_space("stage-finance-outsider")
    outsider = make_staff(other_space, username="stage-finance-outsider")
    outsider_result = client_for(outsider, other_space, native=False).get(url)
    assert response_pair(outsider_result) == (404, "not_found"), outsider_result.content
