"""screens-01a F12: the desk's borrower list says when the active waiver is already accepted."""
from types import SimpleNamespace

from django.utils import timezone

from apps.accounts.models import User
from apps.hardware_requests import direct_loan_serializers
from apps.makerspaces.models import MakerspaceMembership, MakerspaceWaiver


def test_waiver_current_reads_the_active_waiver_once_for_the_whole_list(monkeypatch):
    calls = []

    def active(makerspace_id):
        calls.append(makerspace_id)
        return MakerspaceWaiver(pk=5, makerspace_id=makerspace_id, version=2)

    monkeypatch.setattr(direct_loan_serializers, "active_waiver_for", active)
    person = User(pk=9, username="asha")
    row = {"makerspace_id": 7, "user": person, "waiver_accepted_at": timezone.now()}
    rows = [
        MakerspaceMembership(pk=1, accepted_waiver_id=5, waiver_version_accepted=2, **row),
        MakerspaceMembership(pk=2, accepted_waiver_id=4, waiver_version_accepted=1, **row),
        SimpleNamespace(id=None, user=person, is_guest_pass=True, pass_valid_until=None),
    ]
    data = direct_loan_serializers.DirectLoanMemberSerializer(rows, many=True).data
    assert [item["waiver_current"] for item in data] == [True, False, False]
    assert calls == [7]
