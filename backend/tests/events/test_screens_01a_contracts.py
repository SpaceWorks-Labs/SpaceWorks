"""screens-01a F1, F7: the request and response shapes, without a database."""

import pytest

from apps.accounts.models import User
from apps.bookings.models import BookingSpaceStaffGrant
from apps.bookings.serializers_staff_grants import BookingStaffGrantSerializer
from apps.events.collaborator_services import require_seen_partners
from apps.events.models import EventStaffGrant
from apps.events.programme.commands import ProgrammeConflict
from apps.events.serializers_series_collaboration import SeriesCollaboratorReplaceSerializer
from apps.events.serializers_staff_grants import StaffGrantSerializer
from apps.makerspaces.models import Makerspace


@pytest.mark.parametrize("expected", [[], ["first"], ["first", "second", "gone"]])
def test_a_list_that_is_not_the_current_one_is_a_typed_409(expected):
    spaces = [Makerspace(pk=1, slug="first"), Makerspace(pk=2, slug="second"), Makerspace(pk=3, slug="new")]
    with pytest.raises(ProgrammeConflict) as refused:
        require_seen_partners(spaces, {1, 2}, expected)
    assert refused.value.status_code == 409
    assert refused.value.detail["code"] == "stale_collaborators"
    require_seen_partners(spaces, {1, 2}, ["second", "first"])


def test_the_series_replace_accepts_the_list_the_caller_saw():
    serializer = SeriesCollaboratorReplaceSerializer(data={"slugs": ["a"], "expected_slugs": []})
    assert serializer.is_valid(), serializer.errors
    assert serializer.validated_data["expected_slugs"] == []


@pytest.mark.parametrize("model, serializer", [
    (EventStaffGrant, StaffGrantSerializer), (BookingSpaceStaffGrant, BookingStaffGrantSerializer),
])
@pytest.mark.parametrize("names, shown", [
    ({"display_name": "Asha Rao"}, "Asha Rao"), ({"first_name": "Asha", "last_name": "R"}, "Asha R"), ({}, "asha"),
])
def test_a_grant_row_names_its_person(model, serializer, names, shown):
    row = model(pk=1, user=User(pk=12, username="asha", **names), permissions=[])
    data = serializer(row).data
    assert (data["user"], data["user_name"]) == (12, shown)
