"""GAP-MEMBER3C (1150, 1205): page-builder image uploads over HTTP, for a makerspace and for an organization.

Every write carries the version it was read at (a stale one is the exact 409 and changes nothing). Object storage is the
private in-memory double of `test_l1_assets`; nothing reaches a real bucket. The organization routes are driven by a governor
who also holds a staff role (the surface gate asks for one, `surface_policy.py:103-108`); a stranger being refused 403 on a
real organization is the pinned contract of `tests/flows/test_space_route_sweep_gm3x.py` (decisions 1066, 1205).
"""
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.makerspaces.models_page_cleanup import PublicPageObjectCleanup
from apps.organizations.governance import MANAGE_ORGANIZATION_PROFILE
from apps.organizations.models import Organization, OrganizationMembership
from tests.fixed_roles.helpers import staff_account
from tests.return_helpers import authenticated_client, make_space
from tests.stage4.helpers import bearer_client

from .conftest import page_owner  # noqa: F401
from .test_l1_assets import picture, private_store  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


def _url(kind, name, owner, **extra):
    return reverse(f"{kind}-public-page-{name}", kwargs={"pk": owner.pk, **extra})


def _upload(client, kind, owner, version, alt="Workbench", content=None):
    file = content or picture()
    return client.post(_url(kind, "assets", owner), {"version": version, "file": file, "alt_text": alt}, format="multipart")


def test_the_makerspace_asset_is_uploaded_listed_and_deleted_once_and_bad_uploads_change_nothing(page_owner, private_store):
    space, actor = page_owner
    objects, freed = private_store
    client = authenticated_client(actor)
    claimed = client.put(_url("makerspace", "handle", space), {"version": 0, "handle": "gm3y.assets"}, format="json").data
    assert not PublicPageObjectCleanup.objects.exists()
    bad_alt = _upload(client, "makerspace", space, claimed["version"], alt=" ")
    bad_bytes = _upload(client, "makerspace", space, claimed["version"], content=SimpleUploadedFile("x.png", b"not an image"))
    assert (bad_alt.status_code, bad_bytes.status_code) == (400, 400) and not objects
    assert client.get(_url("makerspace", "editor", space)).data["version"] == claimed["version"]
    created = _upload(client, "makerspace", space, claimed["version"])
    assert created.status_code == 201, created.data
    asset_id = created.data["asset"]["id"]
    assert created.data["asset"]["alt_text"] == "Workbench" and created.data["state"]["version"] == claimed["version"] + 2
    assert [row["id"] for row in created.data["state"]["assets"]] == [asset_id]
    assert len(objects) == 1 and PublicPageObjectCleanup.objects.filter(completed_at__isnull=True).count() == 1
    stale = client.delete(_url("makerspace", "asset", space, asset_id=asset_id), {"version": claimed["version"]}, format="json")
    assert stale.status_code == 409 and stale.data["code"] == "stale_version"
    assert [row["id"] for row in client.get(_url("makerspace", "editor", space)).data["assets"]] == [asset_id]
    gone = client.delete(_url("makerspace", "asset", space, asset_id=asset_id), {"version": created.data["state"]["version"]},
                         format="json")
    assert gone.status_code == 200 and gone.data["assets"] == [] and gone.data["version"] == created.data["state"]["version"] + 1
    again = client.delete(_url("makerspace", "asset", space, asset_id=asset_id), {"version": gone.data["version"]}, format="json")
    assert again.status_code == 404
    assert client.get(_url("makerspace", "editor", space)).data["version"] == gone.data["version"]


@pytest.fixture
def org_editor(private_store):
    space = make_space("gm3y-orgpage-home")
    actor = staff_account(space, "gm3y-org-editor", "inventory_manager")
    org = Organization.objects.create(name="Gm3y Pages", slug="gm3y-pages")
    OrganizationMembership.objects.create(organization=org, user=actor, governance_actions=[MANAGE_ORGANIZATION_PROFILE])
    client = bearer_client(actor, recent=True)
    client.defaults["HTTP_HOST"] = "localhost"
    return org, client


def test_an_organization_governor_runs_the_whole_page_lifecycle_with_exact_statuses_and_versions(org_editor, private_store):
    org, client = org_editor
    objects, _freed = private_store
    state = client.get(_url("organization", "editor", org)).data
    assert state["version"] == 0
    claimed = client.put(_url("organization", "handle", org), {"version": 0, "handle": "Gm3y.Pages"}, format="json")
    assert claimed.status_code == 200 and claimed.data["handle"] == "gm3y.pages", claimed.data
    created = _upload(client, "organization", org, claimed.data["version"])
    assert created.status_code == 201, created.data
    asset_id = created.data["asset"]["id"]
    assert len(objects) == 1 and created.data["state"]["version"] == claimed.data["version"] + 2
    saved = client.put(_url("organization", "editor", org), {"version": created.data["state"]["version"],
                       "document": created.data["state"]["document"]}, format="json")
    assert saved.status_code == 200 and saved.data["draft_revision_id"] and not saved.data["published_revision_id"]
    preview = client.post(_url("organization", "preview", org), {"version": saved.data["version"],
                          "document": saved.data["document"]}, format="json")
    assert preview.status_code == 200
    assert client.get(_url("organization", "editor", org)).data["version"] == saved.data["version"]
    published = client.post(_url("organization", "publish", org), {"version": saved.data["version"],
                            "draft_revision_id": saved.data["draft_revision_id"]}, format="json")
    assert published.status_code == 200 and published.data["published_revision_id"] == saved.data["draft_revision_id"]
    stale = client.post(_url("organization", "unpublish", org), {"version": saved.data["version"]}, format="json")
    assert stale.status_code == 409 and stale.data["code"] == "stale_version"
    withdrawn = client.post(_url("organization", "unpublish", org), {"version": published.data["version"]}, format="json")
    assert withdrawn.status_code == 200 and not withdrawn.data["published_revision_id"]
    removed = client.delete(_url("organization", "asset", org, asset_id=asset_id), {"version": withdrawn.data["version"]},
                            format="json")
    assert removed.status_code == 200 and removed.data["assets"] == []
    missing = client.delete(_url("organization", "asset", org, asset_id=asset_id), {"version": removed.data["version"]},
                            format="json")
    assert missing.status_code == 404
    released = client.delete(_url("organization", "handle", org), {"version": removed.data["version"]}, format="json")
    assert released.status_code == 200 and not released.data["handle"]
    cooled = client.put(_url("organization", "handle", org), {"version": released.data["version"], "handle": "another.pages"},
                        format="json")
    assert cooled.status_code == 409, cooled.data
