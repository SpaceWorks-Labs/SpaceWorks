"""GAP-MEMBER2C (decisions 1169, 1174): the personal notification contract routes in their closed states.

Driven with the `contract` world (one space, one member with a verified Telegram endpoint, a fake provider):

* revoking an endpoint twice is 200 both times and keeps the first `revoked_at`;
* starting a connection for a channel the space never configured is exactly 404 `not_found` and creates no challenge;
* a challenge that belongs to another member answers verify exactly like an unknown challenge (404, same body);
* the manager's channel test for a channel that is switched off is 404 and audits nothing.
"""
import pytest
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.integrations.models_endpoints import NotificationEndpoint, NotificationEndpointChallenge
from tests.notifications_contract.conftest import contract  # noqa: F401  (fixture)
from tests.return_helpers import make_member

pytestmark = pytest.mark.django_db
START = {"consent": True, "consent_version": "v1"}


def _client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def _base(space):
    return f"/api/v1/integrations/makerspace/{space.pk}"


def test_revoking_an_endpoint_twice_is_200_both_times_and_keeps_the_first_stamp(contract):  # noqa: F811
    api = _client(contract.user)
    url = _base(contract.space) + f"/personal/endpoints/{contract.endpoint.pk}"
    assert api.delete(url).status_code == 200
    first = NotificationEndpoint.objects.get(pk=contract.endpoint.pk).revoked_at
    assert first is not None
    again = api.delete(url)
    assert (again.status_code, again.data) == (200, {"revoked": True})
    assert NotificationEndpoint.objects.get(pk=contract.endpoint.pk).revoked_at == first


def test_starting_a_channel_the_space_never_configured_is_404_and_creates_no_challenge(contract):  # noqa: F811
    response = _client(contract.user).post(_base(contract.space) + "/personal/endpoints/start",
                                           {"channel": "slack", **START}, format="json")
    assert (response.status_code, response.data["code"]) == (404, "not_found")
    assert not NotificationEndpointChallenge.objects.exists()


def test_another_members_challenge_answers_verify_exactly_like_an_unknown_one(contract):  # noqa: F811
    other = make_member("gm2c-contract-other", contract.space, membership_role="member")
    started = _client(other).post(_base(contract.space) + "/personal/endpoints/start",
                                  {"channel": "telegram", **START}, format="json")
    assert started.status_code == 201
    mine = _client(contract.user)
    foreign = mine.post(_base(contract.space) + f"/personal/challenges/{started.data['challenge_id']}/verify", {}, format="json")
    unknown = mine.post(_base(contract.space) + "/personal/challenges/987654/verify", {}, format="json")
    assert (foreign.status_code, foreign.data) == (unknown.status_code, unknown.data) == (404, unknown.data)
    assert NotificationEndpointChallenge.objects.get(pk=started.data["challenge_id"]).consumed_at is None


def test_the_manager_test_of_a_switched_off_channel_is_404_and_audits_nothing(contract):  # noqa: F811
    manager = make_member("gm2c-contract-manager", contract.space)
    contract.config.enabled = False
    contract.config.save(update_fields=["enabled"])
    response = _client(manager).post(_base(contract.space) + "/channels-test",
                                     {"channel": "telegram", "endpoint_id": contract.endpoint.pk}, format="json")
    assert response.status_code == 404
    assert not AuditLog.objects.filter(action="notification.channel_tested").exists()


def test_the_manager_test_of_an_enabled_channel_reaches_the_provider_once_and_audits_it(contract):  # noqa: F811
    from django.utils import timezone

    manager = make_member("gm2c-contract-live", contract.space)
    mine = NotificationEndpoint.objects.create(
        makerspace=contract.space, user=manager, configuration=contract.config, channel="telegram", provider="telegram",
        destination="private-456", provider_subject="user-456", identity_digest="b" * 64,
        integration_identity=contract.config.integration_identity, integration_generation=contract.config.generation,
        verified_at=timezone.now(), consented_at=timezone.now(), consent_version="v1")
    response = _client(manager).post(_base(contract.space) + "/channels-test",
                                     {"channel": "telegram", "endpoint_id": mine.pk}, format="json")
    assert response.status_code == 200 and response.data["accepted"] is True
    assert AuditLog.objects.filter(action="notification.channel_tested").count() == 1
