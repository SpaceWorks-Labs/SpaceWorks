"""Seeded object switch contracts, shard 1/3; browser and real native staff grants."""
import pytest

from tests.modules.switch_matrix_object_contracts import case_id, object_cases
from tests.modules.switch_matrix_object_helpers import run_object_case

pytestmark = pytest.mark.django_db
CASES = object_cases(0)
assert len(CASES) <= 150


@pytest.mark.parametrize("case", CASES, ids=[case_id(case) for case in CASES])
def test_object_switch_off_is_inert_and_on_restores_the_same_object(case):
    run_object_case(case)


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("method", ["GET", "POST", "PATCH", "PUT"])
def test_signatory_detail_unsupported_methods_keep_the_typed_405_on_both_transports(native, method):
    from django.urls import reverse
    from tests.modules.switch_matrix_object_helpers import object_world, retained

    _space, client, objects = object_world(native)
    before = retained(objects)
    url = reverse("events-programme-admin-certificate-signatory-detail", kwargs={"pk": objects["event"].pk, "slot": 1})
    response = getattr(client, method.lower())(url, {}, format="json")
    assert (response.status_code, response.data["code"]) == (405, "method_not_allowed")
    assert response["Allow"] == "DELETE"
    assert response.data["detail"]
    assert retained(objects) == before
