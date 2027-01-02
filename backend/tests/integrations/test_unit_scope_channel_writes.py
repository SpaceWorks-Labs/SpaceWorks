"""unit-scope-wider-3 r4 F1: staff limited to one unit read the message channels and change none (decision 2252)."""
from unittest.mock import create_autospec
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APIClient

from apps.accounts import rbac
from apps.integrations import (
    notification_api_access as access, notification_api_channels as channels, notification_configuration as configuration,
    notification_slack_oauth as oauth, notification_slack_views as chat_views, notification_wa_twilio_views as twilio,
)
from apps.integrations.models_endpoints import ChannelConfiguration, NotificationEndpointChallenge
from apps.integrations.notification_proofs import digest
from tests.admin_api.unit_scope_3_support import ACTOR, SPACE, limits, refused  # noqa: F401
from tests.fixed_roles.helpers import staff_account
from tests.p2_chat.conftest import chat, no_network  # noqa: F401
from tests.return_helpers import authenticated_client
from tests.unit_scope_helpers import confine, refused as refused_response, units

MANAGE = rbac.Action.MANAGE_MAKERSPACE


class _UnreadBody:
    """A request whose body and session must not be looked at before the refusal."""
    user = ACTOR

    @property
    def data(self):
        raise AssertionError("the body was read before the unit was asked")


@pytest.mark.parametrize("view,method,kwargs", [
    (channels.ChannelSettingsView, "patch", {"channel": "whatsapp"}),
    (chat_views.SlackInstallStartView, "post", {}),
    (chat_views.ChatInstallationView, "post", {}),
    (twilio.TwilioWhatsAppTemplateRefreshView, "post", {}),
])
def test_each_write_view_asks_for_the_whole_space_first(view, method, kwargs, limits, monkeypatch):  # noqa: F811
    monkeypatch.setattr(access, "contract_space", lambda *a, **k: SPACE)
    limits.narrow = {MANAGE}
    assert refused(getattr(view(), method), _UnreadBody(), SPACE.pk, **kwargs)


def _no_locks(monkeypatch, module, rows):
    monkeypatch.setattr(module, "tenant_write", lambda *a: nullcontext())
    monkeypatch.setattr(module, "transaction", NS(atomic=nullcontext))
    monkeypatch.setattr(module, "lock_domain_parent", create_autospec(module.lock_domain_parent, side_effect=lambda *a, **k: rows))


def test_the_writer_asks_again_under_the_lock(limits, monkeypatch):  # noqa: F811
    rows = NS(get_or_create=Mock(side_effect=AssertionError("wrote for a limited manager")))
    _no_locks(monkeypatch, configuration, rows)
    monkeypatch.setattr(configuration, "lock_makerspace", create_autospec(configuration.lock_makerspace, return_value=None))
    monkeypatch.setattr("apps.integrations.messaging.locks.advisory_lock", lambda *a: None)
    monkeypatch.setattr(rbac, "is_space_manager_identity", lambda *a: True)
    limits.narrow = {MANAGE}
    assert refused(configuration.configure.__wrapped__, SPACE, ACTOR, "whatsapp", {"enabled": False})


def test_an_installation_is_not_saved_for_somebody_limited_since_the_start(limits, monkeypatch):  # noqa: F811
    row = NS(generation=1, save=Mock(), set_credentials=Mock())
    _no_locks(monkeypatch, oauth, NS(get=lambda **k: row))
    monkeypatch.setattr(oauth, "enter_pii_fence", lambda *a: None)
    monkeypatch.setattr(oauth, "assert_mapped_write_allowed", lambda *a: None)
    monkeypatch.setattr(oauth.audit, "record", lambda *a, **k: None)
    monkeypatch.setattr(access, "contract_space", lambda *a, **k: SPACE)
    config = NS(pk=1, makerspace_id=SPACE.pk, makerspace=SPACE, generation=1, channel="slack")
    limits.narrow = {MANAGE}
    assert refused(oauth.save_install, config, ACTOR, {"bot_token": "x"}, "T1")
    row.save.assert_not_called()
    limits.narrow = set()
    assert oauth.save_install(config, ACTOR, {"bot_token": "x"}, "T1") is row
    row.save.assert_called_once()


def test_the_slack_return_is_refused_before_its_state_is_used(limits, monkeypatch):  # noqa: F811
    monkeypatch.setattr(oauth, "read_state", lambda *a, **k: (NS(user=ACTOR), "code"))
    monkeypatch.setattr(access, "contract_space", lambda *a, **k: SPACE)
    monkeypatch.setattr(oauth, "tenant_write", Mock(side_effect=AssertionError("the state was used")))
    limits.narrow = {MANAGE}
    assert refused(oauth.claim_install, NS(makerspace_id=SPACE.pk), "state")


def _row(config):
    return ChannelConfiguration.objects.filter(pk=config.pk).values(
        "enabled", "generation", "credentials", "integration_identity").get()


@pytest.mark.django_db(transaction=True)
def test_a_limited_manager_changes_no_channel_and_a_whole_space_one_does(chat):  # noqa: F811
    case = chat("slack")
    space, config = case.space, case.config
    lead, boss = staff_account(space, "channels-lead"), staff_account(space, "channels-boss")
    confine(space, lead, units(space)[0])
    api, whole = authenticated_client(lead), authenticated_client(boss)
    base = f"/api/v1/integrations/makerspace/{space.pk}"
    before = _row(config)
    assert refused_response(api.patch(base + "/channels/slack", {"enabled": False}, format="json"))
    assert refused_response(api.patch(base + "/channels/whatsapp", {"credentials": {"account_sid": "x"}}, format="json"))
    for path in ("/slack/install/start", "/mattermost/installation", "/discord/installation",
                 "/whatsapp/twilio/templates/refresh"):
        assert refused_response(api.post(base + path, {}, format="json")), path
    assert _row(config) == before
    assert not ChannelConfiguration.objects.filter(makerspace=space, channel="whatsapp").exists()
    for path in ("/channels", "/channels/slack"):
        assert api.get(base + path).status_code == 200  # reading stays open
    assert whole.patch(base + "/channels/slack", {"enabled": False}, format="json").status_code == 200
    assert _row(config)["enabled"] is False


@pytest.mark.django_db(transaction=True)
def test_a_slack_return_saves_nothing_for_a_manager_limited_since_the_start(chat, monkeypatch):  # noqa: F811
    case = chat("slack")
    provider = Mock(side_effect=AssertionError("Slack was asked"))
    monkeypatch.setattr("apps.integrations.notification_slack.api", provider)
    challenge = NotificationEndpointChallenge.objects.create(
        makerspace=case.space, user=case.user, configuration=case.config, code_digest=digest("proof"),
        integration_generation=case.config.generation, integration_identity=case.config.integration_identity,
        expires_at=timezone.now() + timedelta(minutes=10), consented_at=timezone.now(), consent_version="slack-install")
    before = _row(case.config)
    confine(case.space, case.user, units(case.space)[0])
    answer = APIClient().post(f"/api/v1/integrations/makerspace/{case.space.pk}/slack/oauth/callback",
                              {"code": "c", "state": oauth.state_for(challenge, "proof", purpose="install")}, format="json")
    assert refused_response(answer)
    provider.assert_not_called()
    with pytest.raises(PermissionDenied):
        oauth.save_install(case.config, case.user, {"bot_token": "x"}, "T9")
    challenge.refresh_from_db()
    assert challenge.consumed_at is None and _row(case.config) == before
