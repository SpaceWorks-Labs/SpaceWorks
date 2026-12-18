"""GAP-MEMBER3B (1150): the makerspace page builder over HTTP, one lifecycle with exact statuses and versions.

claim handle -> save draft -> stale save -> preview -> publish -> unpublish -> release handle -> cooldown. Every write
carries the version it was read at; a stale one is the exact 409 and changes nothing. Authority, foreign-space and
archived-space refusals for the same routes are the pinned sweep (`tests/flows/test_space_route_sweep_gm3x.py`).
"""
import pytest
from django.urls import reverse

from apps.makerspaces.models import MakerspacePublicPage
from tests.return_helpers import authenticated_client

from .conftest import page_owner  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


def _url(name, space):
    return reverse(f"makerspace-public-page-{name}", kwargs={"pk": space.pk})


def test_the_page_builder_lifecycle_is_exact_and_a_stale_version_is_the_409_that_changes_nothing(page_owner):
    space, actor = page_owner
    client = authenticated_client(actor)
    state = client.get(_url("editor", space)).data
    assert state["version"] == 0 and not MakerspacePublicPage.objects.exists()
    claimed = client.put(_url("handle", space), {"version": 0, "handle": "Gm3x.Lab"}, format="json")
    assert claimed.status_code == 200 and claimed.data["handle"] == "gm3x.lab", claimed.data
    saved = client.put(_url("editor", space), {"version": claimed.data["version"], "document": claimed.data["document"]},
                       format="json")
    assert saved.status_code == 200 and saved.data["version"] == claimed.data["version"] + 1
    assert saved.data["draft_revision_id"] and not saved.data["published_revision_id"]
    stale = client.put(_url("editor", space), {"version": claimed.data["version"], "document": saved.data["document"]},
                       format="json")
    assert stale.status_code == 409, stale.data
    assert client.get(_url("editor", space)).data["version"] == saved.data["version"]
    preview = client.post(_url("preview", space), {"version": saved.data["version"], "document": saved.data["document"]},
                          format="json")
    assert preview.status_code == 200
    assert client.get(_url("editor", space)).data["version"] == saved.data["version"]
    published = client.post(_url("publish", space), {"version": saved.data["version"],
                                                     "draft_revision_id": saved.data["draft_revision_id"]}, format="json")
    assert published.status_code == 200 and published.data["published_revision_id"] == saved.data["draft_revision_id"]
    withdrawn = client.post(_url("unpublish", space), {"version": published.data["version"]}, format="json")
    assert withdrawn.status_code == 200 and not withdrawn.data["published_revision_id"]
    released = client.delete(_url("handle", space), {"version": withdrawn.data["version"]}, format="json")
    assert released.status_code == 200 and not released.data["handle"]
    cooled = client.put(_url("handle", space), {"version": released.data["version"], "handle": "another.lab"}, format="json")
    assert cooled.status_code == 409, cooled.data


def test_a_bad_document_is_the_400_and_changes_nothing(page_owner):
    space, actor = page_owner
    client = authenticated_client(actor)
    state = client.put(_url("handle", space), {"version": 0, "handle": "gm3x2.lab"}, format="json").data
    saved = client.put(_url("editor", space), {"version": state["version"], "document": state["document"]}, format="json").data
    bad = client.put(_url("editor", space), {"version": saved["version"], "document": {"sections": "nope"}}, format="json")
    assert bad.status_code == 400
    after = client.get(_url("editor", space)).data
    assert (after["version"], after["published_revision_id"]) == (saved["version"], None)
