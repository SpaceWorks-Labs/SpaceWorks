"""A file the store will not delete is marked for the next sweep, and that mark is a write like any other: it holds the
space first, so a space being moved or restored never gets a change behind its back."""
from types import SimpleNamespace

import pytest

from apps.card_designs import photo_batch_files
from apps.makerspaces import models, storage_reservation_cleanup, storage_reservation_uploads, storage_reservations

RECEIPT = SimpleNamespace(pk=5, makerspace_id=7)


@pytest.fixture
def steps(monkeypatch):
    found = []
    monkeypatch.setattr(storage_reservation_uploads, "_lock_space", lambda space_id, **_more: found.append(("space", space_id)))
    return found


def test_a_failed_delete_ends_its_lease_with_the_space_held(steps, monkeypatch):
    row = SimpleNamespace(next_attempt_at=None, save=lambda update_fields: steps.append(("write", tuple(update_fields))))
    monkeypatch.setattr(storage_reservations, "claimed_receipt", lambda *_args: steps.append("receipt") or row)
    storage_reservation_uploads._end_lease.__wrapped__(RECEIPT, "1", "now")
    assert steps == [("space", 7), "receipt", ("write", ("next_attempt_at",))]


def test_an_unwanted_file_is_due_at_once_with_the_space_held(steps, monkeypatch):
    rows = SimpleNamespace(update=lambda **values: steps.append(values))
    monkeypatch.setattr(storage_reservation_uploads, "Reservation",
                        SimpleNamespace(objects=SimpleNamespace(filter=lambda **_kw: rows)))
    storage_reservation_uploads.due_at.__wrapped__(RECEIPT, "now")
    assert steps == [("space", 7), {"expires_at": "now"}]


@pytest.mark.parametrize("space_takes_writes", [True, False])
def test_a_batch_photo_that_stays_behind_is_reported_and_stops_nothing(monkeypatch, space_takes_writes):
    marked = []

    def due_at(receipt, when):
        if not space_takes_writes:
            raise RuntimeError("the space is being moved")
        marked.append(receipt.pk)

    def refused(*_args, **_kw):
        raise RuntimeError("the store is away")

    monkeypatch.setattr(models.StorageQuotaReservation, "objects", SimpleNamespace(
        filter=lambda **_kw: SimpleNamespace(first=lambda: RECEIPT)))
    monkeypatch.setattr(storage_reservation_cleanup, "cleanup", refused)
    monkeypatch.setattr(storage_reservation_uploads, "due_at", due_at)
    assert photo_batch_files.discard_file("card-photo-batches/7/a.png") is False
    assert marked == ([5] if space_takes_writes else [])
