"""screens-07 r2 F1 and F2 over HTTP: a guardian recorded by e-mail gets a link, connects their account and signs."""
from urllib.parse import unquote

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.makerspaces import guardian_link, minors
from apps.makerspaces.models import MakerspaceMembership, MinorProfile
from tests.makerspaces.test_flow_member_minors_http_gmem3 import _staff, _url
from tests.makerspaces.test_membership_j1 import user
from tests.makerspaces.test_minors_consent import _born, _connect, _setup

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def mails(monkeypatch):
    from types import SimpleNamespace
    sent = []
    monkeypatch.setattr("apps.integrations.dispatch_outbox.dispatch_email",
                        lambda **mail: sent.append(mail) or SimpleNamespace(status="sent"))
    return sent


def _account(name, email):
    account = user(name)
    account.email, account.email_verified_at = email, timezone.now()
    account.save(update_fields=["email", "email_verified_at"])
    return account


def test_the_link_connects_the_right_account_once_and_the_guardian_signs(mails):
    space, staff, child = _setup("guardian-link")
    _connect(space, child)
    saved = _staff(staff).post(_url("admin-minors", space), {
        "user_id": child.pk, "date_of_birth": _born(12), "guardian_name": "Pat", "guardian_email": "pat@example.org"}, format="json")
    assert saved.status_code == 201 and saved.data["guardian_link_sent"] is True
    token = unquote(mails[0]["text_body"].split("#guardian=")[1].split()[0])
    url = _url("member-guardian-consents", space)
    wrong = _staff(_account("gl-wrong", "sam@example.org")).post(url, {"token": token}, format="json")
    assert (wrong.status_code, str(wrong.data["code"])) == (403, "guardian_link_other_email")
    pat = _account("gl-pat", "pat@example.org")
    page = _staff(pat).post(url, {"token": token}, format="json")
    assert page.status_code == 200 and len(page.data["dependents"]) == 1
    assert _staff(pat).post(url, {"token": token}, format="json").status_code == 200
    assert AuditLog.objects.filter(action="membership.minor_guardian_linked", makerspace=space).count() == 1
    profile = MinorProfile.objects.get(user=child, makerspace=space)
    assert profile.guardian_user_id == pat.pk and minors.current_consent(profile) is None  # the link signs nothing


def test_a_later_staff_change_ends_the_link(mails):
    space, staff, child = _setup("guardian-link-late")
    _connect(space, child)
    profile = minors.record_minor(staff, space, child, date_of_birth=_born(12), guardian_name="Pat", guardian_email="pat@example.org")
    token = guardian_link.make_token(profile)
    minors.record_minor(staff, space, child, date_of_birth=_born(12), guardian_phone="+14155550123")
    late = _staff(_account("gl-late", "pat@example.org")).post(_url("member-guardian-consents", space), {"token": token}, format="json")
    assert (late.status_code, str(late.data["code"])) == (404, "guardian_link_invalid")


def test_a_guardian_who_left_the_space_stays_on_a_phone_correction(mails):
    space, staff, child = _setup("guardian-kept")
    _connect(space, child)
    guardian = user("gl-gone")
    minors.record_minor(staff, space, child, date_of_birth=_born(12), guardian_user=guardian)
    assert not MakerspaceMembership.objects.filter(user=guardian, makerspace=space).exists()
    saved = _staff(staff).post(_url("admin-minors", space), {
        "user_id": child.pk, "date_of_birth": _born(12), "guardian_user_id": guardian.pk, "guardian_phone": "+14155550123"}, format="json")
    assert saved.status_code == 201 and saved.data["guardian_user_id"] == guardian.pk and mails == []
