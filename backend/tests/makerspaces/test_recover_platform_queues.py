"""RECOVER-PLATFORM (decision 1217): the platform approval queues and the space finance/security writes, over HTTP.

* `admin-platform-subdomain-request-approve|reject` and `admin-platform-archive-request-approve`, from a pending
  request (live) and from every decided one (closed): a decided request answers with a typed refusal and nothing moves;
* `admin-makerspace-security-lock` PUT/DELETE: lock, unlock, an archived space, and the role gate;
* `admin-makerspace-payment-settings` PATCH: only a Space Manager of that space may write.
"""
import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace, MakerspaceArchiveRequest, MakerspaceSecurityLock, SubdomainRequest
from apps.makerspaces.role_catalog import ROLE_CATALOG
from tests.fixed_roles.helpers import staff_account
from tests.r2_superadmin_local.helpers import api, manager, space, superadmin

pytestmark = pytest.mark.django_db
KEY = "security.passkeys_allowed"


def _audited(action):
    return AuditLog.objects.filter(action=action).count()


# ---------------------------------------------------------------- subdomain requests


def _subdomain(lab, status=SubdomainRequest.Status.PENDING, label="rcp"):
    extra = {} if status == SubdomainRequest.Status.PENDING else {"decided_at": timezone.now()}
    return SubdomainRequest.objects.create(makerspace=lab, requested_label=label, status=status, **extra)


def test_a_pending_subdomain_request_is_approved_and_provisioned(settings):
    settings.PLATFORM_DOMAIN_SUFFIX = ".space-works.test"
    lab = space("rcp-sub-approve")
    row = _subdomain(lab, label="rcpapprove")
    response = api(superadmin("rcp-sub-root")).post(
        reverse("admin-platform-subdomain-request-approve", args=[row.pk]))
    assert response.status_code == 200 and response.json()["status"] == "approved"
    assert Makerspace.objects.get(pk=lab.pk).frontend_domain == "rcpapprove.space-works.test"
    assert _audited("makerspace.subdomain_request_approved") == 1


@pytest.mark.parametrize("status", [SubdomainRequest.Status.APPROVED, SubdomainRequest.Status.REJECTED])
def test_a_decided_subdomain_request_is_refused_by_approve_and_reject_and_nothing_moves(settings, status):
    settings.PLATFORM_DOMAIN_SUFFIX = ".space-works.test"
    lab = space(f"rcp-sub-{status}")
    row = _subdomain(lab, status, label="rcpdecided")
    root = api(superadmin(f"rcp-sub-root-{status}"))
    for name in ("admin-platform-subdomain-request-approve", "admin-platform-subdomain-request-reject"):
        response = root.post(reverse(name, args=[row.pk]))
        assert response.status_code == 400, name
        assert response.json()["detail"] == "This web address request is already decided."
    assert SubdomainRequest.objects.get(pk=row.pk).status == status
    assert Makerspace.objects.get(pk=lab.pk).frontend_domain in ("", None)
    assert _audited("makerspace.subdomain_request_approved") == 0 == _audited("makerspace.subdomain_request_rejected")


def test_a_pending_subdomain_request_is_rejected_and_audited_once(settings):
    settings.PLATFORM_DOMAIN_SUFFIX = ".space-works.test"
    lab = space("rcp-sub-reject")
    row = _subdomain(lab)
    root = api(superadmin("rcp-sub-reject-root"))
    response = root.post(reverse("admin-platform-subdomain-request-reject", args=[row.pk]))
    assert response.status_code == 200 and response.json()["status"] == "rejected"
    assert _audited("makerspace.subdomain_request_rejected") == 1
    assert root.post(reverse("admin-platform-subdomain-request-reject", args=[row.pk])).status_code == 400
    assert _audited("makerspace.subdomain_request_rejected") == 1
    assert root.post(reverse("admin-platform-subdomain-request-reject", args=[987654])).status_code == 404


# ---------------------------------------------------------------- archive requests


def _archive(lab, status):
    extra = {} if status == "pending" else {"resolved_at": timezone.now(), "resolution_note": "Decided earlier."}
    return MakerspaceArchiveRequest.objects.create(makerspace=lab, status=status, reason="We are closing.", **extra)


@pytest.mark.parametrize("status", ["approved", "declined", "withdrawn"])
def test_a_decided_archive_request_cannot_be_approved_again(status):
    lab = space(f"rcp-arch-{status}")
    row = _archive(lab, status)
    response = api(superadmin(f"rcp-arch-root-{status}")).post(
        reverse("admin-platform-archive-request-approve", args=[row.pk]), {"note": "again"}, format="json")
    assert response.status_code == 409 and response.json()["code"] == "archive_request_not_pending"
    assert MakerspaceArchiveRequest.objects.get(pk=row.pk).status == status
    assert Makerspace.objects.get(pk=lab.pk).archived_at is None
    assert _audited("makerspace.archive_request_approved") == 0


def test_a_pending_archive_request_is_approved_and_archives_the_space():
    lab = space("rcp-arch-live")
    row = _archive(lab, "pending")
    response = api(superadmin("rcp-arch-live-root")).post(
        reverse("admin-platform-archive-request-approve", args=[row.pk]), {"note": "ok"}, format="json")
    assert response.status_code == 200 and response.json()["status"] == "approved"
    assert Makerspace.objects.get(pk=lab.pk).archived_at is not None
    assert _audited("makerspace.archive_request_approved") == 1


# ---------------------------------------------------------------- security lock


def _lock_url(lab, key=KEY):
    return reverse("admin-makerspace-security-lock", kwargs={"makerspace_id": lab.pk, "key": key})


def test_a_platform_lock_is_put_and_deleted_on_a_live_space_with_audit():
    lab = space("rcp-lock-live")
    root = api(superadmin("rcp-lock-root"))
    put = root.put(_lock_url(lab), {"floor": False, "note": "Insurer requires it"}, format="json")
    assert put.status_code == 200 and MakerspaceSecurityLock.objects.filter(makerspace=lab).count() == 1
    assert _audited("makerspace.security_setting_locked") == 1
    deleted = root.delete(_lock_url(lab))
    assert deleted.status_code == 200 and not MakerspaceSecurityLock.objects.filter(makerspace=lab).exists()
    assert _audited("makerspace.security_setting_unlocked") == 1
    again = root.delete(_lock_url(lab))
    assert again.status_code == 404 and again.json()["code"] == "not_locked"
    assert _audited("makerspace.security_setting_unlocked") == 1


def test_an_archived_space_refuses_a_lock_put_and_delete_and_keeps_its_lock_state():
    lab = space("rcp-lock-archived")
    root = api(superadmin("rcp-lock-archived-root"))
    assert root.put(_lock_url(lab), {"floor": False}, format="json").status_code == 200
    Makerspace.objects.filter(pk=lab.pk).update(archived_at=timezone.now())
    # A closed space answers a write like one that is not there.
    assert root.put(_lock_url(lab), {"floor": False}, format="json").status_code == 404
    assert root.delete(_lock_url(lab)).status_code == 404
    assert MakerspaceSecurityLock.objects.filter(makerspace=lab).count() == 1
    assert _audited("makerspace.security_setting_unlocked") == 0


@pytest.mark.parametrize("slug", [role.slug for role in ROLE_CATALOG])
def test_no_built_in_role_may_put_or_delete_a_security_lock(slug):
    lab = space(f"rcp-lock-{slug}".replace("_", "-"))
    client = api(staff_account(lab, f"rcp-lock-actor-{slug}", slug))
    assert client.put(_lock_url(lab), {"floor": False}, format="json").status_code == 403
    assert client.delete(_lock_url(lab)).status_code == 403
    assert not MakerspaceSecurityLock.objects.exists() and _audited("makerspace.security_setting_locked") == 0


def test_anonymous_and_a_plain_member_cannot_lock_and_a_superadmin_without_proof_is_asked_to_reauthenticate():
    from django.contrib.auth import get_user_model
    from rest_framework.test import APIClient

    from tests.stage4.helpers import bearer_client

    lab = space("rcp-lock-anon")
    member = get_user_model().objects.create_user(username="rcp-lock-member", access_status="active")
    assert APIClient().put(_lock_url(lab), {"floor": False}, format="json").status_code == 401
    assert APIClient().delete(_lock_url(lab)).status_code == 401
    assert api(member).put(_lock_url(lab), {"floor": False}, format="json").status_code == 404  # no standing: as if missing
    root = superadmin("rcp-lock-noproof")
    for verb, body in (("put", {"floor": False}), ("delete", None)):
        response = getattr(bearer_client(root), verb)(_lock_url(lab), body, format="json")
        assert response.status_code == 403 and response.json()["code"] == "recent_reauth_required", verb
    assert not MakerspaceSecurityLock.objects.exists()


# ---------------------------------------------------------------- payment settings roles


@pytest.mark.parametrize("slug", [role.slug for role in ROLE_CATALOG if role.slug != "space_manager"])
def test_only_a_space_manager_may_patch_the_payment_settings(slug):
    lab = space(f"rcp-pay-{slug}".replace("_", "-"))
    url = reverse("admin-makerspace-payment-settings", args=[lab.pk])
    client = api(staff_account(lab, f"rcp-pay-actor-{slug}", slug))
    expected = 404 if slug == "member" else 403  # a member has no staff standing: as if the space were missing
    assert client.patch(url, {"default_currency": "EUR"}, format="json").status_code == expected, slug
    assert _audited("payments.settings_updated") == 0


def test_the_payment_settings_patch_refuses_anonymous_and_a_foreign_manager_and_accepts_the_home_manager():
    from rest_framework.test import APIClient

    lab, away = space("rcp-pay-home"), space("rcp-pay-away")
    url = reverse("admin-makerspace-payment-settings", args=[lab.pk])
    assert APIClient().patch(url, {"default_currency": "EUR"}, format="json").status_code == 401
    away_client = api(manager(away))
    foreign = away_client.patch(url, {"default_currency": "EUR"}, format="json")
    missing = away_client.patch(
        reverse("admin-makerspace-payment-settings", args=[987654]), {"default_currency": "EUR"}, format="json")
    assert (foreign.status_code, missing.status_code) == (404, 404)
    assert _audited("payments.settings_updated") == 0
    home = api(manager(lab)).patch(url, {"default_currency": "EUR"}, format="json")
    assert home.status_code == 200 and home.json()["default_currency"] == "eur"
    assert _audited("payments.settings_updated") == 1
