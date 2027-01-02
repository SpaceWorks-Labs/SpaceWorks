"""`_gates` reports spaces that never opened (servability L2). No database."""
from apps.accounts import account_deletion as service


def test_importing_and_cancelled_spaces_count_as_gated(monkeypatch):
    asked = {}

    class Spaces:
        def filter(self, **rule):
            asked.update(rule)
            return self

        def values_list(self, *args, **kwargs):
            return [3]

    monkeypatch.setattr(service, "assert_write_allowed", lambda pk: None)
    monkeypatch.setattr(service.Makerspace, "objects", Spaces())
    assert service._gates({2, 3}) == {3}
    assert set(asked["lifecycle_state__in"]) == {"importing", "aborted"} and asked["pk__in"] == {2, 3}
