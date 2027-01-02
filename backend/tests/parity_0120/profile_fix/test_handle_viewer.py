"""Decision 549: public handle pointers and cards preserve richer profile concealment."""
import pytest
from django.conf import settings
from django.utils import timezone

from apps.makerspaces.account_profile import account_profile_for, save_profile
from apps.makerspaces.models import AccountProfile, PublicHandle
from apps.makerspaces.public_page_access import resolve_handle
from tests.parity_0120.profile_fix.conftest import client_for, make_person, make_space

pytestmark = pytest.mark.django_db
URL = "/api/v1/public/page-handles/{}/"


@pytest.fixture
def ada():
    return make_person("ada", make_space("space-a", public_site_enabled=False))


@pytest.fixture
def grace():
    return make_person("grace", make_space("space-b"))


def handle_of(user):
    account_profile_for(user)
    return PublicHandle.objects.get(user=user).handle


def expected_pointer(handle):
    origin = (settings.PUBLIC_APP_BASE_URL or "http://localhost:5000").rstrip("/")
    return {
        "kind": "member",
        "handle": handle,
        "canonical_url": f"{origin}/@{handle}",
        "redirected": False,
        "content_url": f"/api/v1/public/profiles/{handle}/",
    }


def profile_with_private_content(user):
    profile = save_profile(user, {"bio": "Hidden biography", "show_about": False})
    profile.projects.create(title="Unpublished project", public_visible=False)
    return profile


def assert_public_card(client, handle):
    pointer = client.get(URL.format(handle))
    assert pointer.status_code == 200
    assert pointer.json() == expected_pointer(handle)

    card = client.get(pointer.json()["content_url"])
    assert card.status_code == 200
    assert card.json() == {
        "display_name": "Ada",
        "avatar_url": None,
        "handle": handle,
        "bio": "",
        "projects": [],
        "memberships": [],
    }


def assert_concealed(client, url, missing_url):
    refused = client.get(url)
    missing = client.get(missing_url)
    assert refused.status_code == missing.status_code == 404
    assert refused.content == missing.content
    assert refused.json() == {"detail": "Not found.", "code": "not_found"}


def assert_anonymous_profile_content_is_concealed(client, handle):
    for suffix in ("activity", "events", "projects"):
        assert_concealed(
            client,
            f"/api/v1/public/profiles/{handle}/{suffix}",
            f"/api/v1/public/profiles/nonexistent-handle/{suffix}",
        )


def test_signed_in_member_resolves_a_non_open_web_profile(ada, grace):
    handle = handle_of(ada)
    response = client_for(grace).get(URL.format(handle))
    assert response.status_code == 200 and response.data["kind"] == "member"
    assert "private" in response["Cache-Control"] and "no-store" in response["Cache-Control"]


def test_logged_out_visitor_gets_the_card_without_open_web_consent(ada):
    profile = profile_with_private_content(ada)
    assert profile.is_visible is True
    assert profile.public_visible is False
    assert profile.public_consented_at is None

    handle = handle_of(ada)
    visitor = client_for()
    assert_public_card(visitor, handle)
    assert_anonymous_profile_content_is_concealed(visitor, handle)


def test_open_web_profile_resolves_logged_out(ada):
    handle = handle_of(ada)
    save_profile(ada, {"public_visible": True, "publication_consent": True})
    assert client_for().get(URL.format(handle)).status_code == 200


def test_hidden_profile_serves_the_card_and_conceals_richer_content(ada, grace):
    profile = profile_with_private_content(ada)
    # The legacy fields are no longer writable through save_profile.
    AccountProfile.objects.filter(pk=profile.pk).update(
        is_visible=False, public_visible=True, public_consented_at=timezone.now(),
    )

    handle = handle_of(ada)
    visitor = client_for()
    member = client_for(grace)
    assert_public_card(visitor, handle)
    assert_public_card(member, handle)
    assert_anonymous_profile_content_is_concealed(visitor, handle)
    assert_concealed(
        member,
        f"/api/v1/profiles/by-account/{ada.pk}/",
        "/api/v1/profiles/by-account/2147483647/",
    )


def test_share_card_resolution_stays_anonymous(ada):
    profile_with_private_content(ada)
    handle = handle_of(ada)

    claim, pointer = resolve_handle(handle)  # No viewer, as in the share handler.
    assert claim.user_id == ada.pk
    assert pointer == expected_pointer(handle)
