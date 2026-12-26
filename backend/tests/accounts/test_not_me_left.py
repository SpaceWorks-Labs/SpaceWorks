"""PostgreSQL: what "this wasn't me" could not end at once, and staff roles given by an invitation since."""

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts import (security_alerts, security_not_me_left, security_not_me_links, security_not_me_review,
                           staff_invitation_acceptance)
from apps.accounts.mfa_challenges import digest
from apps.accounts.models import StaffInvitation
from apps.accounts.services_password_reset_confirmation import alert_reset
from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.secrets import encrypt_value
from tests.accounts.account_factories import grant_staff_role
from tests.accounts.login_risk_helpers import mail, person  # noqa: F401
from tests.accounts.test_account_undo_rules_pg import resets  # noqa: F401
from tests.accounts.test_email_change_2263 import _change, _not_me, _token
from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db
RAW = "not-me-left-invitation"


def _invitation(space, sender, **values):
    return StaffInvitation.objects.create(
        makerspace=space, role=space.roles.get(slug="inventory_manager"),
        email_ciphertext=encrypt_value("new@example.test"), created_by=sender,
        expires_at=timezone.now() + timedelta(days=2), **{"token_digest": digest(RAW), **values})


def _alerted(user, mail, capture):  # noqa: F811
    with capture(execute=True):
        security_alerts.create(user, "new_device")
    return _token(mail, "security_login_new_device")


def test_a_refused_invitation_is_dead_at_once_and_closed_later(
        mail, resets, django_capture_on_commit_callbacks, monkeypatch):  # noqa: F811
    space, user = make_space("left-open"), person("left-open")
    token = _alerted(user, mail, django_capture_on_commit_callbacks)
    row = _invitation(space, user)
    with monkeypatch.context() as refused:
        refused.setattr(security_not_me_links, "_end_invitations", lambda *args: 0)
        refused.setattr(security_not_me_left, "_close_row", _refuse)
        answer = _not_me(token, django_capture_on_commit_callbacks).data
    row.refresh_from_db()
    assert answer["closing_later"] is True and row.revoked_at is None, answer
    with pytest.raises(ValidationError):
        staff_invitation_acceptance._open(RAW, space.slug)
    security_not_me_left.close_all()
    row.refresh_from_db()
    assert row.revoked_at is not None


def _refuse(*_args):
    raise RuntimeError("space is being moved")


def _accepted(space, user, invited):
    row = _invitation(space, user, role_snapshot=["inventory_manager"])
    grant_staff_role(invited, space, role_slug="inventory_manager")
    StaffInvitation.objects.filter(pk=row.pk).update(accepted_at=timezone.now(), accepted_by=invited)


def _held(space, person_):
    return MakerspaceMembership.staff_tracks.filter(makerspace=space, user=person_, status="active").exists()


def test_neither_the_click_nor_the_daily_run_takes_an_accepted_role(
        mail, resets, django_capture_on_commit_callbacks):  # noqa: F811
    space, user, invited = make_space("left-accepted"), person("left-inviter"), person("left-invited")
    grant_staff_role(user, space, role_slug="space_manager")
    token = _alerted(user, mail, django_capture_on_commit_callbacks)
    _accepted(space, user, invited)
    answer = _not_me(token, django_capture_on_commit_callbacks).data
    security_not_me_left.close_all()
    assert answer["staff_to_review"] is True and _held(space, invited), answer
    listed = security_not_me_review.invited_staff(user)
    assert [(row["person"], row["space"]) for row in listed] == [(invited.display_name or invited.username, space.name)]
    assert not AuditLog.objects.filter(action="staff_role.revoked", makerspace=space).exists()


def test_a_pause_after_wrong_passwords_lists_nobody(
        mail, resets, django_capture_on_commit_callbacks):  # noqa: F811
    space, user, invited = make_space("left-paused"), person("left-paused-inviter"), person("left-paused-invited")
    grant_staff_role(user, space, role_slug="space_manager")
    with django_capture_on_commit_callbacks(execute=True):
        security_alerts.create(user, "lockout")
    token = _token(mail, "security_account_locked")
    _accepted(space, user, invited)
    answer = _not_me(token, django_capture_on_commit_callbacks).data
    assert answer["staff_to_review"] is False and security_not_me_review.invited_staff(user) == [], answer
    assert _held(space, invited)


def test_a_dead_invitation_does_not_block_a_new_one(monkeypatch):
    from apps.accounts import services_staff_invitations as invitations

    space, user = make_space("left-again"), person("left-again")
    grant_staff_role(user, space, role_slug="space_manager")
    first, _raw = invitations.issue(user, space.pk, email="new@example.test", roles=["inventory_manager"])
    monkeypatch.setattr(invitations, "is_dead", lambda row: row.pk == first.pk)
    second, raw = invitations.issue(user, space.pk, email="new@example.test", roles=["inventory_manager"])
    first.refresh_from_db()
    assert second.pk != first.pk and raw and first.revoked_at


def test_later_honest_invitations_are_not_listed_and_a_lost_space_shows_no_name(
        mail, resets, django_capture_on_commit_callbacks):  # noqa: F811
    space, user, invited = make_space("left-window"), person("left-window-inviter"), person("left-window-invited")
    later = person("left-window-later")
    grant_staff_role(user, space, role_slug="space_manager")
    token = _alerted(user, mail, django_capture_on_commit_callbacks)
    _accepted(space, user, invited)
    _not_me(token, django_capture_on_commit_callbacks)
    after = _invitation(space, user, role_snapshot=["inventory_manager"], token_digest="b" * 64)
    grant_staff_role(later, space, role_slug="inventory_manager")
    StaffInvitation.objects.filter(pk=after.pk).update(accepted_at=timezone.now(), accepted_by=later)
    assert [row["person"] for row in security_not_me_review.invited_staff(user)] == [
        invited.display_name or invited.username]
    MakerspaceMembership.staff_tracks.filter(makerspace=space, user=user).update(status="revoked")
    [row] = security_not_me_review.invited_staff(user)
    assert (row["can_remove"], row["person"], row["role"], row["space"]) == (False, "", "", space.name)


@pytest.mark.parametrize("thief_clicks_first", [False, True])
def test_a_thief_cannot_end_the_unsafe_time_before_inviting(
        mail, resets, django_capture_on_commit_callbacks, thief_clicks_first):  # noqa: F811
    """Address moved, password reset by mail there, accomplice invited; then the owner's link at the old address."""
    name = f"theft-{int(thief_clicks_first)}"
    space, user, invited = make_space(name), person(name), person(f"{name}-accomplice")
    grant_staff_role(user, space, role_slug="space_manager")
    with django_capture_on_commit_callbacks(execute=True):
        security_alerts.create(user, "new_device")
    _change(user, mail, django_capture_on_commit_callbacks)
    owners_link = _token(mail, "security_email_changed")
    user.refresh_from_db()
    with django_capture_on_commit_callbacks(execute=True):
        audit.record(user, "user.password_reset_via_email", target=user)
        alert_reset(user)
    if thief_clicks_first:
        _not_me(_token(mail, "security_password_changed"), django_capture_on_commit_callbacks)
    _accepted(space, user, invited)
    answer = _not_me(owners_link, django_capture_on_commit_callbacks).data
    assert answer["staff_to_review"] is True, answer
    user.refresh_from_db()
    assert [row["person"] for row in security_not_me_review.invited_staff(user)] == [
        invited.display_name or invited.username]
