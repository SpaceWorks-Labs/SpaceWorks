"""GAP-MEMBER2 (decision 1168): three staff routes answered an unauthorized caller `400`/`415` for a bad body.

The rule is authorize first. A caller with no authority over the space (or organization) must get the refusal, whatever
the body, and nothing may be written; the owner who is authorized keeps the exact validation answer.

* public-page editor, publish, unpublish, handle, preview and asset routes (makerspace and organization pages):
  `PageEditorBase.initial` now runs the read-side owner authority check before the body is parsed.
* public-stats settings PUT/PATCH: refused before the serializer unless the caller is the Space Manager or holds a live
  area grant (`public_stats_capabilities.holds_any_authority`).
* email-template preview POST: refused before the serializer unless the caller holds any email stream action
  (`deny_local`, the same gate the template list uses).
"""
import pytest

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.makerspaces.models_public_pages import MakerspacePublicPage
from apps.organizations.models import Organization, OrganizationMembership
from tests.r2_superadmin_local.helpers import api, manager, member, space

pytestmark = pytest.mark.django_db

PAGE_WRITES = (
    ("put", ""), ("post", "publish/"), ("post", "unpublish/"), ("put", "handle/"), ("delete", "handle/"),
    ("post", "preview/"), ("delete", "assets/1/"),
)


def _audited():
    return AuditLog.objects.exclude(action="rls.capability_used").count()


def _call(client, verb, url, **extra):
    return getattr(client, verb)(url, {}, format="json", **extra)


@pytest.mark.parametrize("verb,suffix", PAGE_WRITES)
def test_a_member_is_refused_403_on_a_makerspace_page_write_before_the_body_is_read(verb, suffix):
    lab = space("gm2-page-lab")
    before = _audited()
    response = _call(api(member(lab, "gm2-page-member")), verb, f"/api/v1/admin/makerspaces/{lab.pk}/public-page/{suffix}")
    assert (response.status_code, response.data["code"]) == (403, "permission_denied")
    assert not MakerspacePublicPage.objects.exists() and _audited() == before


def test_a_member_upload_to_the_makerspace_page_is_refused_403_not_415_or_400():
    lab = space("gm2-page-upload")
    response = api(member(lab, "gm2-upload-member")).post(
        f"/api/v1/admin/makerspaces/{lab.pk}/public-page/assets/", {}, format="multipart")
    assert (response.status_code, response.data["code"]) == (403, "permission_denied")
    assert not MakerspacePublicPage.objects.exists()


def test_the_space_manager_still_gets_the_exact_validation_answer_for_a_bad_page_body():
    lab = space("gm2-page-owner")
    response = _call(api(manager(lab, "gm2-page-manager")), "put", f"/api/v1/admin/makerspaces/{lab.pk}/public-page/")
    assert response.status_code == 400  # authorized: the body is now validated, as before


@pytest.mark.parametrize("verb,suffix", PAGE_WRITES)
def test_an_account_without_governance_is_refused_403_on_an_organization_page_write(verb, suffix):
    org = Organization.objects.create(name="Gm2 builders", slug="gm2-builders", public_profile_enabled=True)
    plain = User.objects.create_user("gm2-org-plain", account_kind="member")
    OrganizationMembership.objects.create(organization=org, user=plain, governance_actions=[])
    before = _audited()
    response = _call(api(plain), verb, f"/api/v1/admin/organizations/{org.pk}/public-page/{suffix}")
    assert (response.status_code, response.data["code"]) == (403, "permission_denied")
    assert _audited() == before


def test_an_organization_governor_still_gets_the_exact_validation_answer_for_a_bad_page_body():
    org = Organization.objects.create(name="Gm2 governed", slug="gm2-governed", public_profile_enabled=True)
    governor = User.objects.create_user("gm2-org-governor", account_kind="member")
    OrganizationMembership.objects.create(organization=org, user=governor,
                                          governance_actions=["manage_organization_profile"])
    response = _call(api(governor), "put", f"/api/v1/admin/organizations/{org.pk}/public-page/")
    assert response.status_code == 400


@pytest.mark.parametrize("verb", ["put", "patch"])
def test_a_member_is_refused_403_on_public_stats_settings_before_the_body_is_read(verb):
    lab = space("gm2-stats-lab")
    before = _audited()
    response = _call(api(member(lab, "gm2-stats-member")), verb, f"/api/v1/admin/makerspace/{lab.pk}/public-stats-settings")
    assert (response.status_code, response.data["code"]) == (403, "permission_denied")
    assert _audited() == before


@pytest.mark.parametrize("verb", ["put", "patch"])
def test_the_space_manager_keeps_the_exact_stats_validation_answer(verb):
    lab = space("gm2-stats-owner")
    response = _call(api(manager(lab, "gm2-stats-manager")), verb, f"/api/v1/admin/makerspace/{lab.pk}/public-stats-settings")
    assert (response.status_code, response.data["code"]) == (400, "invalid_public_stats_settings")


def test_a_member_cannot_preview_an_email_template_and_the_refusal_does_not_depend_on_the_body():
    lab = space("gm2-mail-lab")
    client = api(member(lab, "gm2-mail-member"))
    url = f"/api/v1/admin/makerspace/{lab.pk}/email-templates/preview"
    bad = _call(client, "post", url)
    good = client.post(url, {"stream": "membership", "audience": "member", "key": "x", "subject": "s",
                             "text_body": "t", "html_body": "h"}, format="json")
    assert (bad.status_code, bad.data["code"]) == (good.status_code, good.data["code"]) == (404, "not_found")


def test_the_space_manager_keeps_the_exact_email_preview_validation_answer():
    lab = space("gm2-mail-owner")
    assert _call(api(manager(lab, "gm2-mail-manager")), "post",
                 f"/api/v1/admin/makerspace/{lab.pk}/email-templates/preview").status_code == 400
