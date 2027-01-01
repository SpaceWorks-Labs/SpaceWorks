"""The write tracker knows the space of a table that has no space column of its own."""
import pytest

from tests import write_admission_tracker as tracker
from tests.write_admission_children import UNWATCHED_CHILDREN, child_owners

ITEM, BATCH = "card_designs_cardphotobatchitem", "card_designs_cardphotobatch"


def test_a_photo_of_a_batch_belongs_to_the_space_of_its_batch():
    assert tracker._ownership()[ITEM] == {"batch_id": [((BATCH, "id", "makerspace_id"),)]}


@pytest.mark.parametrize("statement", [
    f'UPDATE "{ITEM}" SET "file_key" = \'\' WHERE "{ITEM}"."id" = 5',
    f'DELETE FROM "{ITEM}" WHERE "{ITEM}"."id" IN (5)',
])
def test_a_change_of_a_child_asks_its_parent_for_the_space(statement):
    match = tracker.MUTATION.match(statement)
    asked = tracker._change_preview(statement, match, tracker._ownership()[ITEM])
    assert f'FROM "{BATCH}" admission_parent_0' in asked and f'= "{ITEM}"."batch_id"' in asked


def test_a_child_of_a_child_is_followed_up_to_the_space():
    _table, owners = child_owners({
        "events_event": {"makerspace_id": [()]}})["events.CertificateIssueBatchItem"]
    assert owners == {"batch_id": [(("events_certificateissuebatch", "id", "event_id"),
                                    ("events_event", "id", "makerspace_id"))]}


def test_the_list_of_unwatched_children_names_only_real_ones_and_never_grows():
    unwatched = set(child_owners(tracker._ownership()))
    assert unwatched == UNWATCHED_CHILDREN, "a name without a table: remove it"
    assert len(unwatched) <= 43, "a new child table is watched, not listed"
