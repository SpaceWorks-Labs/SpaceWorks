import pytest

from tests.card_designs.flow_cd_world import ABSENT, build, pair, send


@pytest.mark.django_db
def test_staff_cards_hide_foreign_and_missing_spaces_with_the_same_response():
    world = build("staff-card-space-refusal")
    visible_to_neither = [world.space.pk, ABSENT]
    responses = [send(world.fsm, "admin-staff-cards", {"makerspace_id": space_id}, method="get")
                 for space_id in visible_to_neither]
    assert all(pair(response) == (404, "not_found") for response in responses)
    assert responses[0].json() == responses[1].json()
