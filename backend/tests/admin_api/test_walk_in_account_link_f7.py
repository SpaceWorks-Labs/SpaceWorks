"""persona-fx-borrowers F7 (decision 2136): staff send a walk-in the link that makes their own account."""

import pytest
from django.core import signing
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts import walk_in_account_link as link
from apps.audit.models import AuditLog
from tests.accounts.account_factories import make_staff
from tests.admin_api.route_helpers_cx11a_a1 import model, setup
from tests.admin_api.test_flow_staff_desk_1_0_0 import _staff_clients, _walk_in

pytestmark = pytest.mark.django_db
NEW_PASSWORD = "Desk borrower account 2136!"


@pytest.fixture
def mails(monkeypatch):
    sent = []
    monkeypatch.setattr("apps.integrations.dispatch.dispatch_email", lambda **kw: sent.append(kw))
    return sent


def _token(mail):
    return mail["text_body"].split("#account=", 1)[1].split()[0]


def _send(client, space, user_id):
    return client.post(reverse("admin-walk-in-account-link", kwargs={"makerspace_id": space.pk, "user_id": user_id}), format="json")


def _redeem(token, password=NEW_PASSWORD):
    return APIClient().post(reverse("auth-reset-password"), {"account_link": token, "new_password": password}, format="json")


def test_a_walk_in_gets_a_link_redeems_it_once_and_keeps_their_record(mails):
    space, actor, client, foreign, (walk_in, regular) = setup(False)
    _walk_in(walk_in)
    user = walk_in.user
    user.email = "walkin-2136@example.test"
    user.save(update_fields=["email"])
    answer = _send(client, space, user.pk)
    assert answer.status_code == 200, answer.data
    assert answer.data == {"user_id": user.pk, "account_link_sent": True}
    assert [mail["to_email"] for mail in mails] == ["walkin-2136@example.test"]
    assert AuditLog.objects.filter(action=link.SENT, target_id=str(user.pk), makerspace=space).count() == 1
    token = _token(mails[0])
    done = _redeem(token)
    assert done.status_code == 200, done.data
    user.refresh_from_db()
    assert not user.is_walk_in and user.check_password(NEW_PASSWORD)
    assert user.email == "walkin-2136@example.test" and user.email_verified_at is not None  # the link proved the mailbox
    assert model("MakerspaceMembership").objects.filter(pk=walk_in.pk, user=user).exists()  # same person, same history
    again = _redeem(token, "Another desk password 2136!")
    assert again.status_code == 400 and again.data["code"] == "account_link_invalid"


def test_a_newer_link_ends_the_older_one_and_an_expired_one_fails(mails, monkeypatch):
    space, actor, client, foreign, (walk_in, regular) = setup(False)
    _walk_in(walk_in)
    walk_in.user.email = "walkin-older@example.test"
    walk_in.user.save(update_fields=["email"])
    _send(client, space, walk_in.user_id)
    _send(client, space, walk_in.user_id)
    older, newer = (_token(mail) for mail in mails)
    assert _redeem(older).data["code"] == "account_link_invalid"
    monkeypatch.setattr(link, "MAX_AGE", -1)
    assert _redeem(newer).data["code"] == "account_link_invalid"
    assert _redeem(signing.dumps({"u": walk_in.user_id, "s": []}, salt="another")).data["code"] == "account_link_invalid"


def test_refusals_roles_tenancy_and_the_daily_limit(mails):
    space, actor, client, foreign, (walk_in, regular) = setup(False)
    _walk_in(walk_in)
    walk_in.user.email = ""
    walk_in.user.save(update_fields=["email"])
    assert _send(client, space, walk_in.user_id).data["code"] == "account_link_not_possible"  # no e-mail yet
    assert _send(client, space, regular.user_id).status_code == 409  # already an account: nothing to send
    walk_in.user.email = "walkin-limit@example.test"
    walk_in.user.save(update_fields=["email"])
    for api in _staff_clients(space, "machine_manager", "event_manager"):
        assert _send(api, space, walk_in.user_id).status_code == 403
    assert _send(foreign, space, walk_in.user_id).status_code == 404
    assert _send(client, space, 2147483647).status_code == 404
    handover = _staff_clients(space, "handover")[0]  # the desk that named them may send it too
    assert _send(handover, space, walk_in.user_id).status_code == 200
    for _ in range(link.SENDS_PER_DAY - 1):
        assert _send(client, space, walk_in.user_id).status_code == 200
    limited = _send(client, space, walk_in.user_id)
    assert limited.status_code == 429 and limited.data["code"] == "account_link_limit"


def test_an_address_that_became_an_account_is_told_only_to_its_mailbox(mails):
    space, actor, client, foreign, (walk_in, regular) = setup(False)
    _walk_in(walk_in)
    walk_in.user.email = "shared-2136@example.test"
    walk_in.user.save(update_fields=["email"])
    assert _send(client, space, walk_in.user_id).data["account_link_sent"] is True  # staff are not told either way
    make_staff(space, username="owner-2136", password=NEW_PASSWORD, email="shared-2136@example.test")
    taken = _redeem(_token(mails[0]))
    assert taken.status_code == 400 and taken.data["code"] == "account_link_address_taken"
    walk_in.user.refresh_from_db()
    assert walk_in.user.is_walk_in
