"""GAP-MEMBER2C (decisions 1169, 1174): the member profile edit and the profile photo routes, live and closed.

* PATCH profile changes only the named fields and audits their NAMES once; the closed states are exact: a restricted
  account 403, a revoked membership 404, the self-service switch off 404 `feature_disabled`, anonymous 401, and nothing
  is written in any of them;
* the photo routes refuse a platform account (no personal account) 403 on presign, attach and remove;
* removing a photo that is already gone is 200 `has_photo: false` and writes no second audit row.
"""
import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.makerspaces.models import MakerspaceMembership
from tests.accounts.test_flow_member_session_device_states import _session_world
from tests.accounts.test_join_d_profile_photo import objects, person, stage  # noqa: F401  (fixtures)
from tests.r2_superadmin_local.helpers import superadmin
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db(transaction=True)


def _photo():
    return reverse("member-profile-photo")


def _url(space):
    return f"/api/v1/member/makerspaces/{space.pk}/account/profile"


def _audits():
    return AuditLog.objects.filter(action="account.profile_updated").count()


def test_patching_the_profile_changes_only_the_named_fields_and_audits_their_names_once():
    space, user, _other, client = _session_world("gm2c-profile-live")
    before = User.objects.get(pk=user.pk)
    response = client.patch(_url(space), {"display_name": "Gm2c Maker", "first_name": "Maya"}, format="json")
    assert response.status_code == 200 and response.json()["display_name"] == "Gm2c Maker"
    after = User.objects.get(pk=user.pk)
    assert (after.display_name, after.first_name, after.last_name) == ("Gm2c Maker", "Maya", before.last_name)
    row = AuditLog.objects.get(action="account.profile_updated")
    assert row.meta["fields"] == ["display_name", "first_name"]


def test_the_profile_patch_is_closed_exactly_for_a_restricted_account_a_revoked_membership_and_a_switched_off_space():
    space, user, _other, client = _session_world("gm2c-profile-closed")
    body = {"display_name": "Nobody"}
    assert APIClient().patch(_url(space), body, format="json").status_code == 401
    space.enabled_features = sorted(set(space.enabled_features) - {"membership.self_service"})
    space.save(update_fields=["enabled_features"])
    off = client.patch(_url(space), body, format="json")
    assert (off.status_code, str(off.json()["code"])) == (404, "feature_disabled")
    space.enabled_features = sorted({*space.enabled_features, "membership.self_service"})
    space.save(update_fields=["enabled_features"])
    MakerspaceMembership.objects.filter(user=user, makerspace=space).update(status="revoked")
    assert client.patch(_url(space), body, format="json").status_code == 404
    MakerspaceMembership.objects.filter(user=user, makerspace=space).update(status="active")
    User.objects.filter(pk=user.pk).update(access_status=User.AccessStatus.RESTRICTED)
    restricted = authenticated_client(User.objects.get(pk=user.pk)).patch(_url(space), body, format="json")
    assert restricted.status_code == 403
    assert User.objects.get(pk=user.pk).display_name != "Nobody" and _audits() == 0


def test_the_photo_routes_refuse_a_platform_account_with_403_and_change_nothing():
    root = authenticated_client(superadmin("gm2c-photo-root"))
    for method, body in (("post", {"content_type": "image/jpeg", "size": 1000}),
                         ("put", {"object_key": "x", "consent": True}), ("delete", None)):
        refused = getattr(root, method)(_photo(), body, format="json") if body else getattr(root, method)(_photo())
        assert refused.status_code == 403, method
        assert str(refused.json()["code"]) == "member_account_required", method


def test_removing_a_photo_that_is_already_gone_is_200_without_a_second_audit_row(person, objects, django_capture_on_commit_callbacks):  # noqa: F811
    client = authenticated_client(person)
    key = stage(person, objects, "only")
    with django_capture_on_commit_callbacks(execute=True):
        assert client.put(_photo(), {"object_key": key, "consent": True, "consent_version": "2026-12", "consent_locale": "en"}, format="json").status_code == 200
    with django_capture_on_commit_callbacks(execute=True):
        assert client.delete(_photo()).status_code == 200
        again = client.delete(_photo())
    assert again.status_code == 200 and again.json()["has_photo"] is False
    assert AuditLog.objects.filter(action="account.profile_photo_removed", actor=person).count() == 1
