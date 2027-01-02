import json
from email.utils import parseaddr
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock
from uuid import uuid4

import pytest
from django.core.mail import EmailMessage

from apps.integrations import org_sender, push_apns, push_fcm
from apps.organizations.models import OrganizationMembership
from tests.integrations.test_org_sender_gm2c import _client, _url
from tests.organizations.test_org_authority import make_organization, make_user


def test_legacy_organization_sender_controls_do_not_break_mail(monkeypatch):
    log = SimpleNamespace(source_kind="", makerspace=SimpleNamespace(name="Workshop"), pk=1)
    sender = SimpleNamespace(sender_name="Tools\nClub\r\t", reply_to="club@example.test")
    monkeypatch.setattr(org_sender, "sender_for_event", lambda *args: sender)
    mail = EmailMessage("Subject", "Body", "old@example.test", ["recipient@example.test"])

    org_sender.apply(log, mail)

    header = str(mail.message()["From"])
    name, address = parseaddr(header)
    assert "\r" not in header and "\n" not in header
    assert (" ".join(name.split()), address) == ("Tools Club via Workshop", "old@example.test")
    assert mail.reply_to == ["club@example.test"]


@pytest.mark.django_db
def test_organization_sender_rejects_control_characters():
    org = make_organization("line-sender-org")
    actor = make_user("line-sender-manager")
    OrganizationMembership.objects.create(
        organization=org, user=actor, governance_actions=["manage_organization_profile"],
    )
    response = _client(actor).put(
        _url(org.pk), {"sender_name": "Tools\nClub", "reply_to": ""}, format="json",
    )

    assert response.status_code == 400
    assert response.data["sender_name"][0].code == "invalid"


def test_apns_reuses_signed_provider_token(monkeypatch):
    row = SimpleNamespace(apns_private_key=f"sealed-{uuid4()}", apns_team_id="TEAM", apns_key_id="KEY",
                          apns_topic="org.spaceworks.app", get_apns_private_key=lambda: "local-test-key")
    signer = Mock(side_effect=["signed-first", "signed-second"])
    client = MagicMock()
    client.__enter__.return_value = client
    client.post.return_value = SimpleNamespace(status_code=200)
    monkeypatch.setattr(push_apns.jwt, "encode", signer)
    monkeypatch.setattr(push_apns.httpx, "Client", Mock(return_value=client))

    push_apns.send_apns(row, "device-one", "production", "Title", "Body", {})
    push_apns.send_apns(row, "device-two", "production", "Title", "Body", {})

    assert signer.call_count == 1
    authorizations = [call.kwargs["headers"]["authorization"] for call in client.post.call_args_list]
    assert authorizations == ["bearer signed-first", "bearer signed-first"]


def test_fcm_reuses_oauth_but_console_check_signs_in_again(monkeypatch):
    from apps.integrations.platform_credential_checks import check_push

    account = {"client_email": f"{uuid4()}@example.test", "private_key": "local-test-key",
               "token_uri": "https://oauth.example.test/token", "project_id": "line-messages"}
    row = SimpleNamespace(pk=1, fcm_configured=True, apns_configured=False,
                          get_fcm_service_account=lambda: json.dumps(account))
    oauth = SimpleNamespace(status_code=200, json=lambda: {"access_token": "fake-token", "expires_in": 3600})
    sent = SimpleNamespace(status_code=200)
    post = Mock(side_effect=[oauth, sent, sent, oauth])
    monkeypatch.setattr(push_fcm.requests, "post", post)
    monkeypatch.setattr(push_fcm.jwt, "encode", Mock(return_value="fake-assertion"))

    push_fcm.send_fcm(row, "device-one", "Title", "Body", {})
    push_fcm.send_fcm(row, "device-two", "Title", "Body", {})
    assert [call.args[0] for call in post.call_args_list].count(account["token_uri"]) == 1
    assert check_push(row) == {"outcome": "ok", "checked": ["fcm"]}
    assert [call.args[0] for call in post.call_args_list].count(account["token_uri"]) == 2
