"""Mutation pins for the release bootstrap payload and feature runtime gate."""

import pytest

from apps.makerspaces import capability_eligibility, platform
from apps.makerspaces.capabilities import FEATURES, feature_required_modules
from tests.modules.test_gate_mutation_pins_0120 import _space
from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db


def test_bootstrap_makerspace_fields_and_cover_url_fallback(monkeypatch):
    space = _space(
        "mutation-final-fields",
        features=("loans.enabled", "inventory.kiosk"),
        modules=("staff_admin", "public_inventory"),
    )
    space.name = "Foundry Workshop"
    space.location = "North Annex"
    space.cover_image_key = "makerspaces/foundry/cover.png"
    space.public_site_enabled = False
    space.public_inventory_enabled = False
    space.public_landing_page = "inventory"
    cover_url = "https://img.test/cover.png"
    urls = {space.cover_image_key: cover_url}
    monkeypatch.setattr(platform.public_image_storage, "public_url", urls.get)

    payload = platform.bootstrap_payload(space)["makerspace"]
    assert {
        "id": space.id,
        "name": space.name,
        "location": space.location,
        "public_landing_page": space.public_landing_page,
    }.items() <= payload.items()
    assert payload["public_site_enabled"] is False
    assert payload["public_inventory_enabled"] is False
    assert payload["cover_image_url"] == cover_url

    urls[space.cover_image_key] = None
    assert platform.bootstrap_payload(space)["makerspace"]["cover_image_url"] == ""


def test_bootstrap_staff_loan_workflows_follow_loans_switch(settings):
    settings.SPACEWORKS_EDITION = "makerspace"
    space = make_space("mutation-final-workflows")
    # Set the whole configuration so default-enabled modules cannot add workflows.
    space.enabled_modules = ["public_inventory", "request_workflow", "staff_admin"]
    space.enabled_features = []
    payload = platform.bootstrap_payload(space)
    assert payload["modules"] == ["staff_admin"]
    assert "staff_inventory" not in payload["workflows"]
    assert "staff_requests" not in payload["workflows"]

    space.enabled_features = ["loans.enabled"]
    assert platform.bootstrap_payload(space)["workflows"] == [
        "catalog", "request_status", "request_submit", "staff_inventory", "staff_requests",
    ]


def test_bootstrap_geofence_requires_presence_runtime(monkeypatch):
    space = _space("mutation-final-geofence", features=("presence.geofence",), modules=("presence",))
    space.geofence_enabled = True
    space.geofence_latitude = 12
    space.geofence_longitude = 77
    space.geofence_radius_m = 100
    assert space.geofence_effective is True
    assert platform.feature_enabled(space, "presence.geofence") is True

    monkeypatch.setattr(platform, "runtime_active", lambda label: label == "presence")
    assert platform.bootstrap_payload(space)["makerspace"]["geofence_enabled"] is True

    monkeypatch.setattr(platform, "runtime_active", lambda _label: False)
    assert "geofence_enabled" not in platform.bootstrap_payload(space)["makerspace"]


def test_bootstrap_email_enabled_matches_email_availability(monkeypatch):
    space = _space("mutation-final-email")
    monkeypatch.setattr(platform, "email_enabled", lambda: True)
    assert platform.bootstrap_payload(space)["email_enabled"] is True

    monkeypatch.setattr(platform, "email_enabled", lambda: False)
    assert platform.bootstrap_payload(space)["email_enabled"] is False


def test_bootstrap_public_api_contract():
    space = _space("mutation-final-public-api")
    space.public_api_key = "pk_test_mutation_final_gates"

    assert platform.bootstrap_payload(space)["public_api"] == {
        "base_url": "/api/v1",
        "publishable_key": space.public_api_key,
        "inventory_path": f"/api/v1/public/{space.slug}/inventory/",
    }


def test_configured_feature_returns_boolean_when_app_runtime_changes(monkeypatch):
    key = next(key for key in sorted(FEATURES) if FEATURES[key].app_label is not None)
    space = _space("mutation-final-runtime", features=(key,), modules=feature_required_modules(key))

    monkeypatch.setattr(capability_eligibility, "runtime_active", lambda _label: False)
    assert capability_eligibility.configuration_feature_enabled(space, key) is False

    monkeypatch.setattr(capability_eligibility, "runtime_active", lambda _label: True)
    assert capability_eligibility.configuration_feature_enabled(space, key) is True
