"""aud-security P2-F6: a remembered device lifts the automatic block only at its own account's sign-in."""

from types import SimpleNamespace
from unittest import mock

import pytest
from django.test import RequestFactory

from apps.accounts import ip_guard, sign_in_target


@pytest.mark.parametrize("named,expected", [("owner", True), ("victim", False), (None, False)])
def test_only_the_named_accounts_own_device_bypasses_the_block(named, expected):
    owner = SimpleNamespace(pk=1, username="owner")
    accounts = {"owner": owner, "victim": SimpleNamespace(pk=2, username="victim"), None: None}

    def lookup(_request, user=None):
        assert user is not None  # never "any live device"
        return SimpleNamespace(device_hmac="d") if user.pk == owner.pk else None

    with mock.patch.object(sign_in_target, "account_for", return_value=accounts[named]), \
            mock.patch("apps.accounts.device_memory.lookup", side_effect=lookup):
        assert ip_guard.device_bypasses_auto_block(RequestFactory().post("/")) is expected


@pytest.mark.parametrize("payload,expected", [
    (b'{"username": "ada"}', "ada"), (b'{"email": "a@b.test"}', "a@b.test"), (b"[[[]]]", ""), (b"{", ""), (b"", "")])
def test_the_identifier_is_read_from_a_small_json_object_only(payload, expected):
    request = RequestFactory().post("/", data=payload, content_type="application/json")
    assert sign_in_target.identifier_in(sign_in_target.body(request)) == expected
