"""The e-mail module switch is what the member e-mail answer of a space's settings reads first (decision 2448)."""
import pytest

from apps.admin_api.serializers_member_email import _blocked_by, preload
from apps.integrations.models import NotificationPreference
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.switches_census_D13 import world

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_api_contract]
READER = ("apps/admin_api/serializers_member_email.py", "_blocked_by")


def test_member_email_answer_names_the_features_page_while_the_email_module_is_off():
    space = world("d13-member-email", {"email"})
    NotificationPreference.objects.update_or_create(
        makerspace=space, channel="email", feature="members", defaults={"enabled": True})
    rows = NotificationPreference.objects.filter(makerspace=space)

    def answer():
        space.refresh_from_db()
        return _blocked_by(space, "members", preload({}, [space]))

    reader_cycle(space, "email", answer, expected_on=None, expected_off="features", readers={READER},
                 retained=(rows,))
