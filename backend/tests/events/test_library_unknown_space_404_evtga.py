"""EVT-GAP-A: the certificate library answers a missing makerspace id exactly like an existing foreign one.

Before the fix a missing id hit the write fence first (no fence row -> fail closed) and answered 503
`pii_write_fenced`, while an existing foreign space answered 404: an existence oracle (decision 733).
"""
import pytest
from django.urls import reverse

from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import l6_space, make_staff

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("name,kwargs,method", [
    ("events-programme-library-artwork-finalize", {"template_id": 1, "artwork_id": 1}, "post"),
    ("events-programme-library-artwork-reserve", {"template_id": 1}, "post"),
])
def test_missing_space_answers_the_same_404_as_a_foreign_space(name, kwargs, method):
    own, foreign = l6_space("lib-own"), l6_space("lib-foreign")
    client = client_for(make_staff(foreign, "lib-foreign-manager"))
    body = {"content_type": "image/png", "content_length": 100} if name.endswith("reserve") else {}

    def answer(space_id):
        response = getattr(client, method)(reverse(name, kwargs={"makerspace_id": space_id, **kwargs}), body, format="json")
        return response.status_code, response.data.get("code")

    assert answer(own.pk) == (404, "not_found")
    assert answer(999999991) == answer(own.pk)
