"""aud-security-3 LMI-F2: a hand-over never tells an unknown account id from one that does not collect here."""
import pytest

from apps.accounts.models import User
from tests.l5_local.helpers import client, setup, staff

pytestmark = pytest.mark.django_db


def test_a_stranger_and_a_missing_account_get_the_same_answer():
    space, manager, payer = setup("handover-hide", "billing.collection_sheet")
    collector = staff("handover-hide", space, "space_manager")
    stranger = User.objects.create_user(username="handover-stranger", access_status="active")

    def hand_over(pk):
        return client(manager).post(f"/api/v1/admin/makerspace/{space.pk}/billing/cash-handovers", {
            "collector_id": pk, "amount": "5.00", "currency": "INR", "note": ""}, format="json")

    missing = hand_over(99999999)
    assert missing.status_code == 404
    for person in (stranger, payer):
        refused = hand_over(person.pk)
        assert (refused.status_code, refused.content) == (404, missing.content)
    assert hand_over(collector.pk).status_code != 404
