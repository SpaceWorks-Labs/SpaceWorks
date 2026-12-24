"""screens-05 F26: a deletion blocker names the space, so the page never shows a bare id."""
from types import SimpleNamespace

from apps.accounts import account_deletion_blockers as blockers
from apps.accounts.serializers_account_deletion import AccountDeletionBlockerSerializer
from apps.makerspaces.models import Makerspace


def test_blocker_names_its_space(monkeypatch):
    space = SimpleNamespace(slug="kochi", name="Kochi Lab")
    monkeypatch.setattr(type(Makerspace.objects), "filter", lambda self, **kwargs: SimpleNamespace(first=lambda: space))
    monkeypatch.setattr("apps.makerspaces.website_directory.public_url", lambda *args: "https://lab.example/member/")
    value = blockers.blocker("upcoming_bookings", makerspace_id=12, detail="Cancel upcoming bookings.")
    assert value["makerspace_name"] == "Kochi Lab"
    assert AccountDeletionBlockerSerializer(value).data["makerspace_name"] == "Kochi Lab"
    assert blockers.blocker("open_orders", organization_id=3, detail="x")["makerspace_name"] is None
