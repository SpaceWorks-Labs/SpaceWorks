from types import SimpleNamespace

import pytest
from django.core.exceptions import ValidationError
from rest_framework.exceptions import PermissionDenied

from apps.accounts.models import User
from apps.makerspaces import domain_verification, hosting, invitation_request_services, lifecycle_purge, servability
from apps.makerspaces.models import InvitationRequest, Makerspace
from tests.makerspaces.test_archive_requests import superadmin, user


def test_host_parser_returns_none_for_an_out_of_range_port():
    assert hosting.canonical_host("example.test:" + "9" * 5000) is None


def test_domain_operator_requires_a_live_platform_identity():
    person = SimpleNamespace(is_superuser=True, role="superadmin", account_kind="member", is_authenticated=True,
                             is_active=True, access_status="active", retired_at=None, merged_into_id=None)
    assert domain_verification.is_operator(person) is False
    person.account_kind = "platform"
    assert domain_verification.is_operator(person) is True
    person.is_active = False
    assert domain_verification.is_operator(person) is False


@pytest.mark.django_db
def test_purge_rechecks_platform_authority_before_touching_the_graph():
    actor = superadmin("line-spaces-purge-actor")
    User.objects.filter(pk=actor.pk).update(is_active=False)
    with pytest.raises(ValidationError) as refusal:
        lifecycle_purge.purge_locked(None, actor, None)
    assert refusal.value.code == "platform_superadmin_required"


@pytest.mark.django_db
def test_host_cache_excludes_paused_spaces_even_for_a_platform_viewer():
    domain = "paused-cache.example.test"
    Makerspace.objects.create(
        name="Paused cache", slug="paused-host-cache", frontend_domain=domain,
        frontend_domain_status=Makerspace.DomainStatus.VERIFIED, lifecycle_state=Makerspace.LifecycleState.SUSPENDED,
    )
    hosting.invalidate()
    try:
        with servability.request_scope():
            servability.admit_superadmin(superadmin("host-cache-platform"))
            assert servability.superadmin_admitted() is True
            assert domain not in hosting.verified_frontend_domains()
            assert servability.superadmin_admitted() is True
        assert domain not in hosting.verified_frontend_domains()
    finally:
        hosting.invalidate()


@pytest.mark.django_db
def test_decline_invitation_requires_current_membership_authority():
    space = Makerspace.objects.create(name="Invitation scope", slug="invitation-scope")
    row = InvitationRequest.objects.create(makerspace=space, name="Applicant", email="applicant@example.test")

    with pytest.raises(PermissionDenied) as refusal:
        invitation_request_services.decline_request(user("unscoped-reviewer"), row)

    assert (refusal.value.status_code, refusal.value.detail.code) == (403, "permission_denied")
    row.refresh_from_db()
    assert row.status == InvitationRequest.Status.PENDING
