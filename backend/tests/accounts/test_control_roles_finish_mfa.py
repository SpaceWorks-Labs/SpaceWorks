"""MEMBER-FINISH-A (decisions 1208, 1220): the five account control actions, who may run each, one literal per action.

Anonymous is redirected (302) and, for the accounts.user changelist, sent to re-authenticate rather than executed;
a plain member and a Space Manager are exactly 403 from the control gate. The person's row is identical afterwards,
and the superadmin's own run of the same action (the home control) does change it, so the refusals are real.
"""
import pytest
from django.test import Client

from apps.accounts.models import User
from apps.accounts.models_mfa import UserMFA
from apps.audit.models import AuditLog
from tests.accounts.account_factories import make_staff
from tests.accounts.mfa_helpers import enrolled
from tests.accounts.test_control_actions_gm2b import PASSWORD, _control, _person, _post, _root, keys  # noqa: F401
from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db
MODEL = "accounts.user"


def _snapshot(person):
    row = dict(User.objects.filter(pk=person.pk).values()[0])
    row.pop("last_login", None)
    return row, UserMFA.objects.filter(user=person).count(), AuditLog.objects.exclude(action="rls.capability_used").count()


def _refusals(action, extra):
    root_unused = _root("mfa-roles-root-unused")  # noqa: F841  (a platform account exists, as in production)
    space = make_space("mfa-roles")
    person = _person("mfa-roles-person")
    enrolled(person, recovery_digests=["d"])
    member = _person("mfa-roles-member")
    manager = make_staff(space, username="mfa-roles-manager", password=PASSWORD)
    before = _snapshot(person)
    anonymous = _post(Client(), MODEL, action, [person.pk], **extra)
    assert anonymous.status_code == 302
    assert anonymous["Location"].startswith("/mfa/reauth/?next=%2Fcontrol%2F")
    for account in (member, manager):
        client = Client()
        client.force_login(account)
        assert _post(client, MODEL, action, [person.pk], **extra).status_code == 403
    assert _snapshot(person) == before
    return person


def test_disable_account_is_refused_to_anonymous_member_and_manager_and_the_superadmin_run_disables_the_person():
    person = _refusals("disable_account", {"apply": "1", "reason": "Left the space"})
    assert User.objects.get(pk=person.pk).is_active
    root = _root("mfa-disable-root")
    assert _post(_control(root), MODEL, "disable_account", [person.pk], apply="1", reason="Left the space").status_code == 302
    assert User.objects.get(pk=person.pk).is_active is False


def test_enable_account_is_refused_to_anonymous_member_and_manager_and_the_superadmin_run_enables_the_person():
    person = _person("mfa-enable-person")
    User.objects.filter(pk=person.pk).update(is_active=False)
    space, member = make_space("mfa-enable"), _person("mfa-enable-member")
    manager = make_staff(space, username="mfa-enable-manager", password=PASSWORD)
    assert _post(Client(), MODEL, "enable_account", [person.pk]).status_code == 302
    for account in (member, manager):
        client = Client()
        client.force_login(account)
        assert _post(client, MODEL, "enable_account", [person.pk]).status_code == 403
    assert User.objects.get(pk=person.pk).is_active is False
    assert _post(_control(_root("mfa-enable-root")), MODEL, "enable_account", [person.pk]).status_code == 302
    assert User.objects.get(pk=person.pk).is_active is True


def test_reset_two_step_is_refused_to_anonymous_member_and_manager_and_the_superadmin_run_clears_the_factor():
    person = _refusals("reset_two_step", {"apply": "1", "reason": "Lost the phone"})
    assert UserMFA.objects.get(user=person).enabled_at is not None
    assert _post(_control(_root("mfa-two-root")), MODEL, "reset_two_step", [person.pk], apply="1",
                 reason="Lost the phone").status_code == 302
    assert UserMFA.objects.get(user=person).enabled_at is None


def test_restore_access_is_refused_to_anonymous_member_and_manager_and_the_superadmin_run_restores_the_person():
    person = _person("mfa-restore-person")
    User.objects.filter(pk=person.pk).update(access_status="suspended", restriction_reason="Unreturned tool")
    space, member = make_space("mfa-restore"), _person("mfa-restore-member")
    manager = make_staff(space, username="mfa-restore-manager", password=PASSWORD)
    assert _post(Client(), MODEL, "restore_access", [person.pk]).status_code == 302
    for account in (member, manager):
        client = Client()
        client.force_login(account)
        assert _post(client, MODEL, "restore_access", [person.pk]).status_code == 403
    assert User.objects.get(pk=person.pk).access_status == "suspended"
    assert _post(_control(_root("mfa-restore-root")), MODEL, "restore_access", [person.pk]).status_code == 302
    assert User.objects.get(pk=person.pk).access_status == "active"


def test_reset_password_selected_is_refused_to_anonymous_member_and_manager_and_the_superadmin_run_rotates_it():
    person = _person("mfa-pw-person")
    space, member = make_space("mfa-pw"), _person("mfa-pw-member")
    manager = make_staff(space, username="mfa-pw-manager", password=PASSWORD)
    before = User.objects.get(pk=person.pk).password
    assert _post(Client(), MODEL, "reset_password_selected", [person.pk]).status_code == 302
    for account in (member, manager):
        client = Client()
        client.force_login(account)
        assert _post(client, MODEL, "reset_password_selected", [person.pk]).status_code == 403
    assert User.objects.get(pk=person.pk).password == before
    assert _post(_control(_root("mfa-pw-root")), MODEL, "reset_password_selected", [person.pk]).status_code == 302
    assert User.objects.get(pk=person.pk).password != before
