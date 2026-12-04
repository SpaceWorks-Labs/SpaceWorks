import pytest

from apps.managed_hosting.models import PlatformHostingBillingSettings
from tests.hosting_requests.helpers import anonymous

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("managed")]


@pytest.mark.parametrize("environment_open,console_open,expected", [
    (True, True, True),
    (True, False, False),
    (False, True, False),
])
def test_public_config_reports_whether_new_hosting_applications_are_open(settings, environment_open, console_open, expected):
    settings.HOSTING_APPLICATIONS_OPEN = environment_open
    PlatformHostingBillingSettings.objects.update_or_create(pk=1, defaults={"applications_open": console_open})
    response = anonymous().get("/api/v1/config")
    assert response.status_code == 200
    config = response.data["hosting_requests"]
    assert config["enabled"] is True
    assert config["applications_open"] is expected
    assert config["kinds"] == ["makerspace", "organization"]
