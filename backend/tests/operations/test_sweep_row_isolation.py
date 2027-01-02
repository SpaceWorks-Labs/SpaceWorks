"""One row that raises does not stop the rows behind it in the same run (servability L1). No database."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

NOW = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)


def test_an_announcement_that_fails_does_not_stop_the_next(monkeypatch):
    from apps.space_controls import announcements

    tried = []

    def send(pk, now):
        tried.append(pk)
        if pk == 1:
            raise RuntimeError("no")
        return True

    monkeypatch.setattr(announcements.rotation, "take", lambda rows, label, limit, **_more: [1, 2])
    monkeypatch.setattr(announcements, "_send_due_row", send)
    assert announcements.send_due_emails(NOW) == {"announcements": 1, "failed": 2}
    assert tried == [1, 2, 1, 2]


def test_a_trial_that_fails_does_not_stop_the_next(monkeypatch):
    from apps.managed_hosting import trials

    rows = [SimpleNamespace(pk=pk, trial_ends_at=NOW + timedelta(days=1)) for pk in (1, 2)]

    def remind(row, now):
        if row.pk == 1:
            raise RuntimeError("no")
        return True

    monkeypatch.setattr("apps.managed_hosting.hosting_type.hosting_active", lambda: True)
    monkeypatch.setattr(trials.rotation, "batch", lambda *args: rows)
    monkeypatch.setattr(trials, "remind", remind)
    assert trials.sweep(NOW) == {"reminded": 1, "expired": 0, "failed": 1}


@pytest.mark.parametrize("pass_date", [None, NOW.date()])
def test_a_guest_pass_that_fails_stops_only_a_desk_action(monkeypatch, pass_date):
    from apps.makerspaces import guest_pass_lifecycle as passes

    class Rows(list):
        filter = order_by = values_list = lambda self, *args, **kwargs: self

        def __getitem__(self, key):
            return list(self)[key]

    def expire(pk, now):
        if pk == 1:
            raise RuntimeError("no")
        return True

    monkeypatch.setattr(passes.GuestPass, "objects", Rows([1, 2]))
    monkeypatch.setattr(passes, "_expire_pass", expire)
    if pass_date is None:
        assert passes.expire_due_passes(None, NOW) == 1
    else:
        with pytest.raises(RuntimeError):
            passes.expire_due_passes(None, NOW, pass_date=pass_date)
