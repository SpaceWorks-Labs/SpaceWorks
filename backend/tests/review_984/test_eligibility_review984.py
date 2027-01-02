"""REVIEW-984: eligibility correctness and cost."""
import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.groupings import eligibility
from apps.groupings.models_eligibility import EligibilityPolicy
from tests.events.checkin_helpers import make_member
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space

pytestmark = [pytest.mark.django_db]


def test_good_standing_does_not_lock_out_the_non_member_organisation_audience(monkeypatch):
    space = live_space("r984-elig", MODULE_KEYS)
    other = live_space("r984-elig-other", MODULE_KEYS)
    partner = make_member(other, username="r984-partner")  # active account, not a member of `space`
    monkeypatch.setattr(eligibility, "_organisation_ok", lambda *args: True)  # the audience itself admits them
    assert eligibility.evaluate(partner, space, {"audience": "organisation", "good_standing": True})


def test_denied_item_ids_costs_a_constant_number_of_queries():
    space = live_space("r984-elig-n1", MODULE_KEYS)
    other = live_space("r984-elig-n1-other", MODULE_KEYS)
    visitor = make_member(other, username="r984-visitor")

    def cost(rows):
        for number in range(rows):
            EligibilityPolicy.objects.get_or_create(makerspace=space, area="inventory", item_key=f"product:{number + 1}",
                                                    defaults={"rule": {"audience": "members"}})
        with CaptureQueriesContext(connection) as queries:
            assert len(eligibility.denied_item_ids(visitor, space, "inventory")) == rows
        return len(queries)

    small = cost(2)  # measured first: `cost` accumulates overrides, so the larger list must come second
    assert cost(10) <= small + 1  # a public listing must not run one membership query per overridden item
