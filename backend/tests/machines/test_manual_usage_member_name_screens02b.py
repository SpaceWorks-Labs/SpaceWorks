"""screens-02b F22, without a database: a logged-usage row says whose use it was."""
import pytest

from apps.accounts.models import User
from apps.admin_api.serializers_machine_service_printer import TypedManualUsageResponseSerializer
from apps.machines.models import MachineUsageEntry


@pytest.mark.parametrize("member,name", [
    (User(pk=5, username="asha", display_name="Asha Rao"), "Asha Rao"),
    (User(pk=6, username="ravi", display_name=""), "ravi"),
    (None, ""),
])
def test_row_names_the_member(member, name):
    entry = MachineUsageEntry(pk=1, machine_id=2, member=member, duration_minutes=45)
    data = TypedManualUsageResponseSerializer(entry).data
    assert data["member_name"] == name
    assert data["member"] == (member.pk if member else None)
