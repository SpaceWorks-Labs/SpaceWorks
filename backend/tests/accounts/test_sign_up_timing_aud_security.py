"""aud-security F10: sign-up does the slow password hash once whether or not the address is known."""

import pytest

from apps.accounts import services_registration
from tests.return_helpers import make_user

pytestmark = pytest.mark.django_db


def test_a_known_and_a_new_address_hash_the_password_once(monkeypatch):
    make_user("signup-known", email="known@example.test")
    hashed, real = [], services_registration.make_password
    monkeypatch.setattr(services_registration, "make_password", lambda value: hashed.append(value) or real(value))
    for number, email in enumerate(("known@example.test", "new@example.test"), start=1):
        services_registration.register_member("Someone", email, "", "Unusual phrase 9471!")
        assert len(hashed) == number
    created = services_registration.User.objects.get(email="new@example.test")
    assert created.check_password("Unusual phrase 9471!")
