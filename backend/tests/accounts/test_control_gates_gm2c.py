"""GAP-MEMBER2C (decisions 1169, 1174): the two /control/ gate pages in their closed states.

* `mfa/control/` refuses (exactly 403, nothing created) an account the control plane must not admit: a superadmin who
  still has to change the password, and an ordinary member account;
* `mfa/reauth/` sends a session that is not second-factor verified to `/mfa/control/` (302), sends the anonymous visitor to
  the control sign-in, and a wrong password re-renders the form with the refusal and no step-up proof.
"""
import pytest
from django.test import Client

from apps.accounts.models import User
from apps.accounts.models_reauthentication import ReauthenticationSession
from tests.accounts.mfa_helpers import enrolled
from tests.accounts.reauth_helpers import force_recent_control_login

pytestmark = pytest.mark.django_db
PASSWORD = "Control gate password 731!"


def test_the_mfa_gate_refuses_a_superadmin_who_must_change_the_password_and_an_ordinary_member():
    root = User.objects.create_superuser(username="gm2c-gate-root", password=PASSWORD)
    User.objects.filter(pk=root.pk).update(must_change_password=True)
    member = User.objects.create_user(username="gm2c-gate-member", password=PASSWORD)
    for who in (User.objects.get(pk=root.pk), member):
        client = Client()
        client.force_login(who)
        assert client.get("/mfa/control/").status_code == 403, who.username
        assert client.post("/mfa/control/", {"code": "000000"}).status_code == 403, who.username
    ordinary = User.objects.create_superuser(username="gm2c-gate-ok", password=PASSWORD)
    client = Client()
    client.force_login(ordinary)
    admitted = client.get("/mfa/control/")  # the same gate admits a superadmin with nothing pending: straight on
    assert (admitted.status_code, admitted.url) == (302, "/control/")


def test_the_reauth_gate_redirects_an_unverified_session_and_the_anonymous_visitor_and_a_wrong_password_proves_nothing():
    root = User.objects.create_superuser(username="gm2c-reauth-root", password=PASSWORD)
    anonymous = Client().get("/mfa/reauth/")
    assert anonymous.status_code == 302 and anonymous.url.startswith("/control/login/")
    enrolled(root)  # an enrolled superadmin's fresh session still owes the second factor
    unverified = Client()
    unverified.force_login(root)
    assert unverified.get("/mfa/reauth/").url == "/mfa/control/"
    verified = Client()
    force_recent_control_login(verified, root)
    ReauthenticationSession.objects.all().delete()
    wrong = verified.post("/mfa/reauth/", {"password": "not-the-password", "code": "000000"})
    assert wrong.status_code == 200 and b"Identity verification failed" in wrong.content
    assert not ReauthenticationSession.objects.exists()
