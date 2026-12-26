"""PostgreSQL: what "this wasn't me" could not end at once, and staff roles given by an invitation since."""

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts import security_alerts, security_not_me_left, security_not_me_links, staff_invitation_acceptance
from apps.accounts.mfa_challenges import digest
from apps.accounts.models import StaffInvitation
from apps.audit.models import AuditLog
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.secrets import encrypt_value
from tests.accounts.account_factories import grant_staff_role
from tests.accounts.login_risk_helpers import mail, person  # noqa: F401
from tests.accounts.test_account_undo_rules_pg import resets  # noqa: F401
from tests.accounts.test_email_change_2263 import _not_me, _token
from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db
RAW = "not-me-left-invitation"


def _invitation(space, sender, **values):
    return StaffInvitation.objects.create(
        makerspace=space, role=space.roles.get(slug="inventory_manager"),
        email_ciphertext=encrypt_value("new@example.test"), token_digest=digest(RAW), created_by=sender,
        expires_at=timezone.now() + timedelta(days=2), **values)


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


def test_an_accepted_invitation_loses_the_role_it_gave(
        mail, resets, django_capture_on_commit_callbacks):  # noqa: F811
    space, user, invited = make_space("left-accepted"), person("left-inviter"), person("left-invited")
    grant_staff_role(user, space, role_slug="space_manager")
    token = _alerted(user, mail, django_capture_on_commit_callbacks)
    row = _invitation(space, user, role_snapshot=["inventory_manager"])
    grant_staff_role(invited, space, role_slug="inventory_manager")
    StaffInvitation.objects.filter(pk=row.pk).update(accepted_at=timezone.now(), accepted_by=invited)
    answer = _not_me(token, django_capture_on_commit_callbacks).data
    assert answer["removed"]["staff_roles"] == 1, answer
    assert not MakerspaceMembership.staff_tracks.filter(makerspace=space, user=invited, status="active").exists()
    assert AuditLog.objects.filter(action="staff_role.revoked", makerspace=space).exists()
