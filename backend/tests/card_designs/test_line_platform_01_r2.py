"""line-platform-01-r2 R1 (decision 2059): the staff-card revoke reason is a closed set of codes."""
from importlib import import_module
from types import SimpleNamespace

import pytest
from django.apps import apps as live_apps
from django.urls import reverse

from apps.card_designs.serializers_staff_cards import StaffCardReasonSerializer

migration = import_module("apps.card_designs.migrations.0018_staff_card_revoke_reason_codes")


@pytest.mark.parametrize("body,valid,reason", [
    ({}, True, "revoked"), ({"reason": "lost"}, True, "lost"), ({"reason": "other"}, True, "other"),
    ({"reason": "Left in a hurry"}, False, None), ({"reason": ""}, False, None),
    ({"reason": "staff_access_ended"}, True, "staff_access_ended"),  # the codes the system writes are in the set
])
def test_revoke_reason_accepts_only_the_closed_codes(body, valid, reason):
    data = StaffCardReasonSerializer(data=body)
    assert data.is_valid() is valid
    if valid:
        assert data.validated_data["reason"] == reason
    else:
        assert data.errors["reason"][0].code == "invalid_choice"


def test_migration_reason_list_matches_the_model_vocabulary():
    from apps.card_designs.models_staff_cards import STAFF_REVOKE_REASONS
    assert set(migration.REASONS) == set(STAFF_REVOKE_REASONS)


def _world():
    from tests.admin_api.test_flow_staff_cards_1_0_0 import _staff_world
    space, client, _foreign, (first, *_rest) = _staff_world()
    issued = client.post(reverse("admin-staff-cards", kwargs={"makerspace_id": space.pk}),
                         {"membership_id": first.pk}, format="json")
    assert issued.status_code == 201, issued.data
    return client, issued.data["id"]


@pytest.mark.django_db
def test_http_revoke_refuses_free_text_and_stores_a_code():
    from apps.card_designs.models_staff_cards import StaffCard
    client, card_id = _world()
    url = reverse("admin-staff-card-revoke", kwargs={"pk": card_id})
    refused = client.post(url, {"reason": "Left in a hurry"}, format="json")
    assert refused.status_code == 400 and refused.data["reason"][0].code == "invalid_choice"
    assert StaffCard.objects.get(pk=card_id).revoked_at is None
    assert client.post(url, {"reason": "stolen"}, format="json").status_code == 200
    assert StaffCard.objects.get(pk=card_id).revoked_reason == "stolen"


@pytest.mark.django_db
def test_old_free_text_still_reads_and_the_migration_maps_it_to_other():
    from apps.card_designs.models_staff_cards import StaffCard
    from apps.card_designs.staff_card_access import card_row
    client, card_id = _world()
    StaffCard.objects.filter(pk=card_id).update(revoked_reason="Left in a hurry")
    assert card_row(StaffCard.objects.get(pk=card_id))["revoked_reason"] == "Left in a hurry"

    migration.close_reasons(live_apps, SimpleNamespace(connection=SimpleNamespace(alias="default")))
    assert StaffCard.objects.get(pk=card_id).revoked_reason == "other"
    StaffCard.objects.filter(pk=card_id).update(revoked_reason="lost")
    migration.close_reasons(live_apps, SimpleNamespace(connection=SimpleNamespace(alias="default")))
    assert StaffCard.objects.get(pk=card_id).revoked_reason == "lost"


@pytest.mark.django_db
def test_service_stores_other_for_an_unknown_system_reason():
    from apps.card_designs import staff_card_services as services
    from apps.card_designs.models_staff_cards import StaffCard
    _client, card_id = _world()
    card = StaffCard.objects.get(pk=card_id)
    services.revoke_locked(None, card, reason="something new")
    assert StaffCard.objects.get(pk=card_id).revoked_reason == "other"
