"""An audience switch changes live eligibility, without changing any membership or organizer."""
import pytest

from apps.events.organization_audience import OrganizationAudienceRefused, require_organization_audience
from tests.events.organization_audience_helpers import audience_fixture, direct
from tests.modules.switch_gap_helpers_cx11a import policy_cycle

pytestmark = pytest.mark.django_db


def test_organization_audience_switch_refuses_then_restores_same_organization_member():
    space, organizations, _, event, _ = audience_fixture()
    member = direct(organizations[0])
    event.makerspace = space
    def read():
        try:
            return require_organization_audience(event, member)
        except OrganizationAudienceRefused as error:
            return error.status_code, str(error.detail["code"])
    policy_cycle(space, "events.organization_audience", read, None, (403, "organization_audience_disabled"))
