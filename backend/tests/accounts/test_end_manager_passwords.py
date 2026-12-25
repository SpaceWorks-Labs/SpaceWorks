"""The upgrade ends passwords a manager saw or chose and the owner has not replaced (decision 2292)."""

import importlib
from types import SimpleNamespace

import pytest
from django.apps import apps as django_apps
from django.db import connection
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken

from apps.accounts.models import SecurityAlert, User
from apps.accounts.tokens import SpaceWorksRefreshToken
from apps.audit import services as audit
from apps.audit.models import AuditLog

from .ua1_helpers import person, platform

step = importlib.import_module("apps.accounts.migrations._0076_manager_passwords")
OLD = "Known to a manager 19!"
RESET = ("user.password_reset", 7, {"by_superadmin": False})


@pytest.mark.parametrize("rows,known,new_ways", [
    ([RESET], True, set()),
    ([RESET, ("user.password_changed", 5, {})], True, set()),  # whoever held the password could have done it
    ([RESET, ("user.password_reset_via_email", 5, {})], False, set()),
    ([("user.password_reset_via_email", 5, {}), RESET], True, set()),
    ([RESET, ("auth.email_changed", 5, {}), ("user.password_reset_via_email", 5, {})], True, {"auth.email_changed"}),
    ([RESET, ("auth.social_identity_linked", 5, {})], True, {"auth.social_identity_linked"}),
    ([RESET, ("user.password_reset", 1, {"by_superadmin": True})], False, set()),
    ([RESET, ("superadmin.break_glass_space_manager_password_reset", 1, {"by_superadmin": True})], False, set()),
    ([("staff.created", 7, {})], True, set()),
    ([("staff.created", 7, {}), ("user.password_changed", 5, {})], False, set()),
    ([("staff.created", 7, {}), RESET, ("user.password_changed", 5, {})], False, set()),
    # The owner had taken the account over before the manager saw a new password (r3 F6).
    ([("staff.created", 7, {}), ("user.password_changed", 5, {}), RESET, ("user.password_changed", 5, {})], True, set()),
    ([("staff.created", 7, {}), ("user.password_reset_via_email", 5, {}), RESET, ("user.password_changed", 5, {})], True, set()),
    ([("staff.created", 8, {}), RESET, ("user.password_changed", 5, {})], True, set()),
    ([("staff.created", 1, {})], False, set()),  # the platform administrator
    ([RESET, ("account.credentials_revoked", None, {"reason": step.ENDED})], False, set()),
    ([RESET, ("account.credentials_revoked", 5, {"reason": "account.password_changed"})], True, set()),
])
def test_who_may_know_the_stored_password(rows, known, new_ways):
    assert step._known_to_a_manager(rows, admins={1}) == (known, new_ways)


def _run():
    step.end_manager_passwords(django_apps, SimpleNamespace(connection=connection))


def _with_password(name, **fields):
    user = person(name, **fields)
    user.set_password(OLD)
    user.save(update_fields=["password"])
    return user


@pytest.mark.django_db
def test_the_old_password_and_its_sessions_end_once(capsys):
    manager, user = person("pw-manager"), _with_password("pw-person")
    token = SpaceWorksRefreshToken.for_user(user)
    audit.record(manager, "user.password_reset", target=user, meta={"by_superadmin": False})
    _run()
    ended = User.objects.get(pk=user.pk)
    assert not ended.has_usable_password() and ended.credential_generation == user.credential_generation + 1
    assert BlacklistedToken.objects.filter(token__jti=token["jti"]).exists()
    assert SecurityAlert.objects.filter(user=user, kind="password_changed", delivery_state="queued").count() == 1
    row = AuditLog.objects.get(action="account.credentials_revoked", target_id=str(user.pk))
    assert row.meta["reason"] == step.ENDED and f"user_id=[{user.pk}]" in capsys.readouterr().out
    # The person sets a password again another way, then the step runs a second time.
    ended.set_password(OLD)
    ended.save(update_fields=["password"])
    _run()
    assert User.objects.get(pk=user.pk).check_password(OLD)
    assert SecurityAlert.objects.filter(user=user).count() == 1


@pytest.mark.django_db
def test_nobody_else_is_touched():
    manager, admin = person("pw-manager"), platform("pw-admin")
    by_mail, by_admin, own = (_with_password(f"pw-{name}") for name in ("mail", "admin-reset", "own"))
    for user in (by_mail, by_admin):
        audit.record(manager, "user.password_reset", target=user, meta={"by_superadmin": False})
    audit.record(by_mail, "user.password_reset_via_email", target=by_mail)
    audit.record(admin, "user.password_reset", target=by_admin, meta={"by_superadmin": True})
    _run()
    assert all(User.objects.get(pk=user.pk).check_password(OLD) for user in (by_mail, by_admin, own))


@pytest.mark.django_db
def test_an_account_without_an_address_is_named_for_the_administrator(capsys):
    manager, user = person("pw-manager"), _with_password("pw-no-mail", email="")
    audit.record(manager, "user.password_reset", target=user, meta={"by_superadmin": False})
    _run()
    assert not User.objects.get(pk=user.pk).has_usable_password()
    assert f"user_id=[{user.pk}]" in capsys.readouterr().out
    assert AuditLog.objects.get(action="account.credentials_revoked").meta["reason"] == step.ENDED_ASK_ADMIN


@pytest.mark.django_db
def test_the_last_working_superadmin_keeps_the_password(capsys):
    manager, admin = person("pw-manager"), platform("pw-only-admin")
    audit.record(manager, "user.password_reset", target=admin, meta={"by_superadmin": False})
    _run()
    assert User.objects.get(pk=admin.pk).has_usable_password()
    assert "WARNING" in capsys.readouterr().out
    platform("pw-second-admin")
    _run()
    assert not User.objects.get(pk=admin.pk).has_usable_password()
