import pytest

from apps.card_designs.title_cards import title_rows
from apps.makerspaces.models_membership_records import MembershipTitle, MembershipTitleAssignment
from tests.l3_local.helpers import card_space, issue, manager, member


@pytest.mark.django_db
def test_title_counts_only_members_with_live_cards():
    space = card_space("title-card-counts")
    title = MembershipTitle.objects.create(makerspace=space, name="Builder")
    _, cardholder = member(space, "cardholder")
    _, no_card = member(space, "no-card")
    for membership in (cardholder, no_card):
        MembershipTitleAssignment.objects.create(
            makerspace=space, membership=membership, title=title, is_primary=True,
        )
    issue(space, cardholder, manager(space))
    assert title_rows(space)[0]["live_cards"] == 1
