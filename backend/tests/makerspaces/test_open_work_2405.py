"""Decision 2405: staff are told what members still have open before an area is switched off."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.makerspaces.open_work import open_work, open_work_note
from tests.accounts.deletion_factories import registration
from tests.bookings.admin_api_helpers import booking, space, tenant, user

NOTHING = {"loans": 0, "bookings": 0, "event_places": 0, "machine_jobs": 0, "shop_orders": 0}


def test_the_note_names_only_the_open_kinds():
    assert open_work_note(NOTHING) == ""
    assert open_work_note({**NOTHING, "bookings": 3, "shop_orders": 1}) == (
        "3 bookings are still open. 1 shop order is not collected.")


@pytest.mark.django_db
def test_counts_only_what_this_space_has_still_open():
    here, elsewhere = tenant("open-here"), tenant("open-there")
    member = user("open-member")
    later = timezone.now() + timedelta(days=1)
    room = space(here)
    booking(room, member=member, starts_at=later)
    booking(room, member=member)  # already over
    booking(room, member=member, starts_at=later, status="cancelled")
    booking(space(elsewhere), member=member, starts_at=later)
    registration(member, here)
    registration(user("open-cancelled"), here, status="cancelled")

    assert open_work(here.pk) == {**NOTHING, "bookings": 1, "event_places": 1}


@pytest.mark.parametrize("limited,broken", [(True, False), (False, True)])
def test_no_number_for_a_limited_reader_or_a_failed_count(monkeypatch, limited, broken):
    from contextlib import nullcontext
    from types import SimpleNamespace

    from apps.makerspaces import open_work as module

    def counts(_space):
        if broken:
            raise RuntimeError("the database is away")
        return dict(NOTHING)
    monkeypatch.setattr(module, "transaction", SimpleNamespace(atomic=nullcontext))
    monkeypatch.setattr(module, "_limited", lambda reader, makerspace_id: limited)
    monkeypatch.setattr(module, "_counts", counts)
    assert module.open_work(1, object()) is None
    assert open_work_note(None) == "Something may still be open."


@pytest.mark.parametrize("refused", [False, True])
def test_a_stored_file_goes_to_the_sweep_only_when_it_is_refused(monkeypatch, refused):
    from apps.makerspaces import purge_object_receipts as receipts

    claimed = []
    monkeypatch.setattr(receipts, "claim_apart", lambda key, *, public=False: claimed.append((key, public)))

    def attach():
        with receipts.swept_if_refused("machine/1/a.png", public=True):
            if refused:
                raise ValueError("refused")
    if refused:
        with pytest.raises(ValueError):
            attach()
    else:
        attach()
    assert claimed == ([("machine/1/a.png", True)] if refused else [])
