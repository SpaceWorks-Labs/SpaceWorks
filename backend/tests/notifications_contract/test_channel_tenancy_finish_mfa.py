"""MEMBER-FINISH-A (decisions 1208, 1215, 1220): the channel settings PATCH, a foreign space is the same 404 as a missing one.

Home control first (rule 1215): the manager of the space edits its own channel (200). The same manager addressing
another space, and an id that does not exist, are both exactly 404 `not_found`, and the foreign space's channel row is
unchanged.
"""
import pytest
from rest_framework.test import APIClient

from apps.integrations.models_endpoints import ChannelConfiguration
from tests.accounts.reauth_helpers import reauthenticate
from tests.return_helpers import make_member, make_space

pytestmark = pytest.mark.django_db


def test_a_managers_foreign_space_channel_patch_is_the_unknown_id_404_and_changes_nothing(contract):
    manager = make_member("mfa-channel-manager", contract.space)
    foreign = make_space("mfa-channel-foreign")
    ChannelConfiguration.objects.create(makerspace=foreign, channel="telegram", provider="telegram", enabled=False,
                                        integration_identity="bot-foreign")
    api = APIClient()
    reauthenticate(api, manager)
    home = api.patch(f"/api/v1/integrations/makerspace/{contract.space.pk}/channels/telegram",
                     {"credentials": {"bot_token": "mfa-home-secret"}}, format="json")
    assert home.status_code == 200
    refused = api.patch(f"/api/v1/integrations/makerspace/{foreign.pk}/channels/telegram", {"enabled": True}, format="json")
    missing = api.patch(f"/api/v1/integrations/makerspace/{foreign.pk + 9999}/channels/telegram", {"enabled": True}, format="json")
    assert (refused.status_code, refused.data["code"]) == (missing.status_code, missing.data["code"]) == (404, "not_found")
    assert ChannelConfiguration.objects.get(makerspace=foreign, channel="telegram").enabled is False
