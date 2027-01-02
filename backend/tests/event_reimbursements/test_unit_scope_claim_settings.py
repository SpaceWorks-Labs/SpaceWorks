"""unit-scope-wider-3 L2: staff who may file a claim read what the form needs, and no amount of the budget."""
from types import SimpleNamespace as NS

import pytest

from apps.event_reimbursements import staff_claims, views_admin
from tests.admin_api.unit_scope_3_support import ACTOR, SPACE
from tests.event_reimbursements import mea_support as S
from tests.unit_scope_helpers import confine, units

pytestmark = pytest.mark.area_event_reimbursements


def test_the_form_gets_the_currency_and_categories_only(monkeypatch):
    event, asked = NS(pk=5, makerspace_id=SPACE.pk, makerspace=SPACE), []
    monkeypatch.setattr(views_admin, "admin_event", lambda *_a, **_k: (event, True))
    monkeypatch.setattr(staff_claims, "_require_staff_claims", asked.append)
    rows = [NS(currency="INR", allowed_categories=["rail"], category_limits={"rail": 900}), None]
    monkeypatch.setattr(staff_claims, "ReimbursementProgramme",
                        NS(objects=NS(filter=lambda **_k: NS(first=lambda: rows.pop(0)))))
    read = lambda: views_admin.StaffClaimView().get(NS(user=ACTOR), 5).data
    assert read() == {"initialized": True, "currency": "INR", "allowed_categories": ["rail"]}
    assert read() == {"initialized": False}
    assert asked == [SPACE, SPACE]


@pytest.mark.django_db(transaction=True)
def test_a_limited_lead_reads_the_form_settings_and_files(make_world, monkeypatch):
    w, space, client, _objects, url, body = S.build("admin-event-reimbursement-staff-claim", "POST", make_world, monkeypatch)
    confine(space, w.manager, units(space)[0])
    answer = client.get(url)
    assert answer.status_code == 200
    assert set(answer.json()) == {"initialized", "currency", "allowed_categories"}
    assert body["category"] in answer.json()["allowed_categories"] and answer.json()["currency"] == body["currency"]
    space.enabled_features = [key for key in space.enabled_features if key != "events.staff_claims"]
    space.save(update_fields=["enabled_features"])
    assert client.get(url).status_code == 404
