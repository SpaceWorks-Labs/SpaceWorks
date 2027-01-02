import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.presence.models_anthias import SpaceNowConfig
from tests.return_helpers import make_space


@pytest.mark.django_db
def test_public_now_config_requires_presence_even_with_saved_settings():
    space = make_space("fp2-now-config")
    modules = set(space.enabled_modules or ())
    space.enabled_modules = sorted(modules | {"presence"})
    space.save(update_fields=["enabled_modules"])
    config = SpaceNowConfig.objects.create(
        makerspace=space, sections=["machines"], privacy="counts", refresh_seconds=45,
    )
    url = reverse("public-presence-now-config", kwargs={"makerspace_slug": space.slug})
    client = APIClient()
    active = client.get(url)
    assert active.status_code == 200
    assert active.data == {"sections": ["machines"], "privacy": "counts", "refresh_seconds": 45}

    space.enabled_modules = sorted(modules - {"presence"})
    space.save(update_fields=["enabled_modules"])
    refused = client.get(url)
    assert (refused.status_code, refused.data["code"]) == (404, "not_found")
    config.refresh_from_db()
    assert config.sections == ["machines"]
