"""line-platform-02-r2 P1-F1 / L5: /control/ approval is all or nothing on the one onboarding path."""
from types import SimpleNamespace

import pytest
from rest_framework.exceptions import ValidationError

from apps.accounts.models import StaffInvitation
from apps.hosting_requests import provision
from apps.hosting_requests.models import HostingRequest
from apps.makerspaces import module_install
from apps.makerspaces.models import Makerspace
from apps.organizations.models import Organization
from apps.space_controls import onboarding

from .helpers import public_row, superadmin


def test_invite_returns_none_when_email_cannot_be_installed(monkeypatch):
    def refuse(*args, **kwargs):
        raise module_install.ModuleInstallError("plan excludes email")

    monkeypatch.setattr(module_install, "install_module", refuse)
    assert onboarding._invite(object(), SimpleNamespace(enabled_modules=[], pk=1), "a@example.test") is None


def _unavailable(monkeypatch):
    monkeypatch.setattr("apps.accounts.services_staff_invitations.onboarding_available", lambda space: False)


@pytest.mark.django_db
@pytest.mark.usefixtures("managed")
def test_control_approval_rolls_back_when_the_manager_invitation_cannot_be_issued(monkeypatch):
    _unavailable(monkeypatch)
    row, _ = public_row(space_name="No Mail", proposed_slug="no-mail", new_organization_name="No Mail Org")
    with pytest.raises(ValidationError) as error:
        provision.approve_and_create(superadmin(), row.pk)
    assert "Nothing was created" in str(error.value.detail["detail"])
    row.refresh_from_db()
    assert (row.status, row.created_makerspace_id) == (HostingRequest.Status.SUBMITTED, None)
    assert not Makerspace.objects.filter(slug="no-mail").exists() and not Organization.objects.exists()


@pytest.mark.django_db
@pytest.mark.usefixtures("managed")
def test_console_approval_still_reports_unavailable(monkeypatch):
    _unavailable(monkeypatch)
    row, _ = public_row(space_name="Console Mail", proposed_slug="console-mail", new_organization_name="Console Org")
    row, space, status = onboarding.approve(superadmin(), row.pk)
    assert status == "unavailable" and row.created_makerspace_id == space.pk
    assert not StaffInvitation.objects.filter(makerspace=space).exists()


@pytest.mark.django_db
@pytest.mark.usefixtures("managed")
def test_a_failed_organization_invitation_rolls_everything_back(monkeypatch):
    row, _ = public_row(requested_kind="organization", space_name="Doomed", proposed_slug="doomed", location="",
                        new_organization_name="Doomed Org")

    def boom(*args, **kwargs):
        raise RuntimeError("delivery failed")

    monkeypatch.setattr(onboarding, "_invite_organization", boom)
    with pytest.raises(RuntimeError):
        provision.approve_and_create(superadmin("rollback-root"), row.pk)
    row.refresh_from_db()
    assert row.status == "submitted" and row.created_makerspace_id is None
    assert not Makerspace.objects.filter(slug="doomed").exists() and not Organization.objects.exists()
    assert not StaffInvitation.objects.exists()


@pytest.mark.django_db
def test_slug_allocation_recovers_from_a_unique_collision(monkeypatch):
    Makerspace.objects.create(name="First slug", slug="lp02-collision")
    row = HostingRequest.objects.create(space_name="Another space", proposed_slug="lp02-collision", location="")
    real_filter, calls = Makerspace.objects.filter, []

    def racing_filter(*args, **kwargs):
        calls.append(kwargs)
        queryset = real_filter(*args, **kwargs)
        return queryset.none() if len(calls) == 1 else queryset   # the first check races a concurrent create

    monkeypatch.setattr(Makerspace.objects, "filter", racing_filter)
    created = onboarding._create_space(superadmin("collision-root"), row, "Another space", "lp02-collision",
                                       allocate_slug=True)
    assert created.slug == "lp02-collision-2"
