"""Showcase fixtures: two spaces, a few members, a staff manager, and a logged-out client."""
import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.makerspaces.models import Makerspace, MakerspaceMembership, MakerspaceRole
from tests.return_helpers import make_member


@pytest.fixture(autouse=True)
def platform_host(settings):
    settings.INFRA_HOSTS = {*settings.INFRA_HOSTS, "testserver"}


def make_space(slug):
    return Makerspace.objects.create(name=slug.title(), slug=slug)


def make_person(username, *spaces, display_name=""):
    user = User.objects.create_user(
        username=username, email=f"{username}@example.test",
        display_name=display_name or username.title(), access_status=User.AccessStatus.ACTIVE)
    for space in spaces:
        MakerspaceMembership.objects.create(
            user=user, makerspace=space, role=MakerspaceMembership.Role.CUSTOM, status="active",
            assigned_role=MakerspaceRole.objects.get(makerspace=space, slug="member"))
    return user


def client_for(user=None):
    client = APIClient()
    if user is not None:
        client.force_authenticate(user=user)
    return client


@pytest.fixture
def space_a():
    return make_space("space-a")


@pytest.fixture
def space_b():
    return make_space("space-b")


@pytest.fixture
def ada(space_a, space_b):
    return make_person("ada", space_a, space_b)


@pytest.fixture
def grace(space_a):
    return make_person("grace", space_a)


@pytest.fixture
def stranger(space_b):
    return make_person("stranger", space_b)


@pytest.fixture
def manager(space_a):
    return make_member("showcase-manager", space_a)
