"""Review F5: the order names the space's currency, so the close dialog needs no settings route."""
import pytest

from apps.maintenance.work_orders import create_work_order
from apps.payments.models_settings import MakerspacePaymentSettings
from tests.machines.test_work_orders import maintained
from tests.return_helpers import authenticated_client, make_member

pytestmark = pytest.mark.django_db


def test_the_assignees_list_names_the_spaces_currency_and_the_profile_stays_closed():
    w = maintained("wo-currency")
    MakerspacePaymentSettings.objects.update_or_create(makerspace=w.space, defaults={"default_currency": "kwd"})
    person = make_member(f"wo-currency-{w.space.pk}", w.space, "inventory_manager")
    create_work_order(w.staff, w.space, subject_type="machine", subject=w.machines[0], title="Mine", assignee=person)
    api = authenticated_client(person)

    rows = api.get(f"/api/v1/admin/makerspaces/{w.space.pk}/work-orders?assignee=me").json()["results"]

    assert [row["space_currency"] for row in rows] == ["kwd"]
    assert api.get(f"/api/v1/admin/makerspace/{w.space.pk}/profile").status_code == 403
