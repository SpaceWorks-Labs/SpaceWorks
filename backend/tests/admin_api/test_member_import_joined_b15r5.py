"""backend-B15-r5 F4: a member who changed address is not invited again when the row has no number."""
from types import SimpleNamespace

from apps.admin_api import bulk_import_members as members
from apps.makerspaces.models import ImportedMember, MakerspaceMembership, MembershipPlan

MAPPING = {"email": "email", "member_number": "number"}


class _Rows(list):
    def exclude(self, **_):
        return self

    def select_related(self, *_):
        return self

    def filter(self, *_, **__):
        return self

    def values_list(self, *_, **__):
        return self


def test_an_accepted_import_address_is_answered_without_a_number(monkeypatch):
    record = SimpleNamespace(pk=1, status=ImportedMember.Status.ACCEPTED, email="Old@example.test", name="Asha",
                             external_number="A-1", invitation=None, membership=SimpleNamespace(status="active"))
    monkeypatch.setattr(ImportedMember, "objects", SimpleNamespace(filter=lambda **_: _Rows([record])))
    monkeypatch.setattr(MakerspaceMembership, "objects", SimpleNamespace(filter=lambda **_: _Rows()))
    monkeypatch.setattr(MembershipPlan, "objects", SimpleNamespace(filter=lambda **_: _Rows()))
    monkeypatch.setattr("apps.makerspaces.member_unit_scope.narrow_memberships", lambda rows, *_: rows)
    existing = members.existing_state(SimpleNamespace(pk=1))
    planned = members.plan_rows(None, [{"email": "old@example.test", "number": ""},
                                       {"email": "old@example.test", "number": "B-2"}], MAPPING, existing=existing)
    assert planned[0]["reason"] == "already_member"
    assert planned[1]["action"] == "skip"
