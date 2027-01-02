"""ID-programme routes go away while holder records and retention stay available."""

import pytest
import yaml
from django.urls import Resolver404, resolve
from rest_framework.test import APIClient

from apps.admin_api.serializers_makerspace_aux import MakerspaceSwitcherSerializer
from apps.id_programmes.models import IdProgramme, IdProgrammeCard
from apps.makerspaces.capability_purge_plans import BY_KEY
from apps.organizations.models import Organization, OrganizationMakerspace
from apps.separability.registry import pii_fields_for, runtime_active
from apps.separability.tombstones import unavailable_apps
from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db


def test_the_app_and_switcher_report_id_programmes_unavailable():
    assert runtime_active("id_programmes") is False
    assert "id_programmes" in unavailable_apps()

    space = make_space("tombstoned-id-programmes")
    assert "id_programmes" in MakerspaceSwitcherSerializer(space).data["unavailable_apps"]


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/admin/organizations/1/id-programmes",
        "/api/v1/admin/id-programmes/2",
        "/api/v1/admin/id-programmes/2/design",
        "/api/v1/admin/id-programmes/2/archive",
        "/api/v1/admin/id-programmes/2/unarchive",
        "/api/v1/admin/id-programmes/2/approval",
        "/api/v1/admin/id-programmes/2/cards",
        "/api/v1/admin/id-programmes/2/cards/decide",
        "/api/v1/admin/id-programmes/2/imports/preview",
        "/api/v1/admin/id-programmes/2/imports",
        "/api/v1/admin/id-programmes/2/card-jobs",
        "/api/v1/admin/id-programmes/2/card-jobs/preview",
        "/api/v1/admin/id-programme-cards/2",
        "/api/v1/admin/id-programme-cards/2/download",
        "/api/v1/admin/id-programme-cards/2/email",
        "/api/v1/admin/id-programme-cards/2/photo",
        "/api/v1/admin/id-programme-cards/2/photo-request",
        "/api/v1/member/id-programme-invites/accept",
        "/api/v1/public/organizations/demo/id-programmes",
        "/api/v1/public/organizations/demo/id-programmes/maker-pass",
        "/api/v1/public/organizations/demo/id-programmes/maker-pass/join",
        "/api/v1/public/organizations/demo/id-programmes/maker-pass/prefill",
        "/api/v1/public/organizations/demo/id-programmes/maker-pass/join/photo",
    ],
)
def test_no_id_programme_route_resolves(path):
    with pytest.raises(Resolver404):
        resolve(path)


def test_neighbouring_organisation_and_shared_card_routes_still_resolve():
    assert resolve("/api/v1/admin/organizations/1/").url_name == "admin-organization-detail"
    assert resolve("/api/v1/public/organizations/demo/").url_name == "public-organization-detail"
    assert resolve("/api/v1/member/cards").url_name == "member-cards"


def test_the_openapi_schema_does_not_advertise_id_programmes():
    response = APIClient().get("/schema/?format=json")

    assert response.status_code == 200
    paths = yaml.safe_load(response.content)["paths"]
    fragments = ("/id-programmes", "/id-programme-cards", "/id-programme-invites")
    assert [path for path in paths if any(fragment in path for fragment in fragments)] == []


def test_programmes_and_cards_keep_their_retention_registrations():
    space = make_space("retained-id-programmes")
    organization = Organization.objects.create(name="Makers Guild", slug="makers-guild")
    OrganizationMakerspace.objects.create(
        organization=organization, makerspace=space, relationship=OrganizationMakerspace.Relationship.OWNER,
    )
    programme = IdProgramme.objects.create(
        organization=organization, makerspace=space, name="Maker Pass", slug="maker-pass", id_prefix="MAKER",
    )
    photo_key = f"cards/{space.pk}/holder.png"
    card = IdProgrammeCard.objects.create(programme=programme, makerspace=space, photo_object_key=photo_key)

    assert IdProgramme.objects.get(pk=programme.pk).name == "Maker Pass"
    assert IdProgrammeCard.objects.get(pk=card.pk).photo_object_key == photo_key
    assert {field.field_name for field in pii_fields_for("id_programmes.IdProgrammeCard")} == {
        "name", "email", "answers", "status_reason",
    }

    plan = BY_KEY["membership.id_programmes"]
    assert plan.preview(space) == {"id_programmes": 1, "programme_cards": 1, "card_designs": 0}
    keys = []
    plan.private_keys(space, keys.append)
    assert keys == [photo_key]
