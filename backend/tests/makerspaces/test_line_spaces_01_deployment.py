import pytest
from django.utils import timezone

from apps.makerspaces import cors, deployment_modules
from apps.makerspaces.models import Makerspace


@pytest.mark.parametrize("check", [cors.staff_origin_is_registered, cors.member_origin_is_registered])
def test_malformed_origin_is_refused(check):
    assert check("https://[invalid-host") is False


@pytest.mark.django_db
@pytest.mark.parametrize("key", deployment_modules.DEPLOYMENT_MODULE_KEYS.values())
def test_only_archived_spaces_do_not_enable_deployment_identity(key):
    assert deployment_modules.any_makerspace_enables(key) is True
    Makerspace.objects.create(name="Archived space", slug="archived-identity", archived_at=timezone.now(),
                              enabled_modules=[key])

    assert deployment_modules.any_makerspace_enables(key) is False
