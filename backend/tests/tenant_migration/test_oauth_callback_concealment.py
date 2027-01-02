import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.makerspaces.models import Makerspace


@pytest.fixture
def archived_and_missing_ids(db):
    archived = Makerspace.objects.create(name="Archived chat", slug="archived-chat")
    Makerspace.objects.filter(pk=archived.pk).update(archived_at=timezone.now())
    missing_id = archived.pk + 1
    assert not Makerspace.objects.filter(pk=missing_id).exists()
    return archived.pk, missing_id


@pytest.mark.django_db
@pytest.mark.parametrize("channel", ["slack", "mattermost", "discord"])
def test_malformed_oauth_callback_matches_for_archived_and_missing_spaces(channel, archived_and_missing_ids):
    archived_id, missing_id = archived_and_missing_ids
    client = APIClient()

    def malformed_callback(space_id):
        url = reverse(f"notification-{channel}-oauth", kwargs={"makerspace_id": space_id})
        return client.post(url, b'{"state":', content_type="application/json")

    archived_response = malformed_callback(archived_id)
    missing_response = malformed_callback(missing_id)
    assert (archived_response.status_code, archived_response.json()["code"]) == (400, "parse_error")
    assert (missing_response.status_code, missing_response.json()["code"]) == (400, "parse_error")
    assert missing_response.content == archived_response.content


@pytest.mark.django_db
@pytest.mark.parametrize("channel", ["slack", "mattermost", "discord"])
def test_oauth_callback_get_matches_for_archived_and_missing_spaces(channel, archived_and_missing_ids):
    archived_id, missing_id = archived_and_missing_ids
    client = APIClient()
    query = {"state": "state-never-issued", "code": "provider-code"}
    route = f"notification-{channel}-oauth"
    archived_response = client.get(reverse(route, kwargs={"makerspace_id": archived_id}), query)
    missing_response = client.get(reverse(route, kwargs={"makerspace_id": missing_id}), query)

    assert (archived_response.status_code, archived_response.data["proof"].code) == (400, "invalid")
    assert (missing_response.status_code, missing_response.data["proof"].code) == (400, "invalid")
    assert missing_response.content == archived_response.content
