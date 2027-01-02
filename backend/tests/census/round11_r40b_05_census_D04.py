"""Lot B of the D04 missing register, shard 05: exports, purge receipts, upload cleanup, usage counts and waivers."""
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace as NS

import pytest

from tests.census.round11_r40a_00_census_D04 import (
    EDGE, STEPS, ZERO, Rows, case_of, freeze, no_db, nothing, row, table,
)

DAY = timedelta(days=1)


def export_ready(invoke, case, patch):
    from apps.makerspaces import notifications_l4 as module
    freeze(case, patch)
    patch.setattr(module, "_load_membership", lambda envelope: NS(pk=1, user_id=5))
    patch.setattr(module, "revision", lambda pk, job: job)
    envelope = NS(event="data_export_ready", recipient_id=5, makerspace_id=2, revision="3")
    for step, ready in zip(STEPS, (False, False, True)):
        job = row(3, requested_by_id=5, prepared_by_staff=True, status="available", expires_at=case.now + step)
        patch.setattr(module, "scoped", lambda model, space, **_more: Rows(job))
        assert invoke(envelope) is ready, (case.name, step)


def _receipts(patch, module, *rows):
    return table(patch, module.TenantPurgeObjectReceipt, *rows)


def kept_receipt(invoke, case, patch):
    receipt = row(1, next_reconcile_at=None)
    assert invoke(receipt, case.now) is False
    assert receipt.next_reconcile_at == case.now + timedelta(hours=6), case.name


def later_receipt(invoke, case, patch):
    from apps.makerspaces import purge_object_receipts as module
    no_db(patch)
    mine, other = row(1, next_reconcile_at=None), row(2, next_reconcile_at=None)
    _receipts(patch, module, mine, other)
    invoke(1, case.now)
    assert mine.next_reconcile_at == case.now + timedelta(minutes=60) and other.next_reconcile_at is None, case.name


def released_files(invoke, case, patch):
    from apps.makerspaces import purge_object_receipts as module
    freeze(case, patch)
    patch.setattr(module, "settings", NS(AWS_STORAGE_BUCKET_NAME="b", AWS_S3_ENDPOINT_URL=""))
    made = []

    class Receipt:
        objects = NS(bulk_create=made.extend)

        def __init__(self, **fields):
            self.__dict__.update(fields)
    patch.setattr(module, "TenantPurgeObjectReceipt", Receipt)
    invoke("b-key", "a-key", "a-key", "")
    assert [(r.object_key, r.next_reconcile_at) for r in made] == [
        ("a-key", case.now + timedelta(minutes=5)), ("b-key", case.now + timedelta(minutes=5))], case.name


def backed_off(invoke, case, patch):
    from apps.makerspaces import storage_reservation_cleanup as module
    freeze(case, patch)
    claimed = lambda pk, at, cleaning=True: row(pk, cleaning=cleaning, next_attempt_at=at, object_key="k")
    later = case.now + timedelta(minutes=module.FAILURE_BACKOFF_MINUTES)
    for step, free in zip(STEPS, (True, True, False)):
        mine, other = claimed(1, case.now + step), claimed(2, case.now - DAY)
        table(patch, module.Reservation, mine, other)
        invoke(1, case.now)
        assert mine.next_attempt_at == (later if free else case.now + step), (case.name, step)
        assert other.next_attempt_at == case.now - DAY


def _claim_world(case, patch, reservation, finalization=None):
    from apps.evidence import models as evidence
    from apps.makerspaces import storage_reservation_uploads as module
    no_db(patch)
    patch.setattr(module, "_lock_space", lambda pk, **kw: "space")

    class Claimable(Rows):
        def extra(self, select):
            return Rows(*[row(r.pk, claim_version="v") for r in self.rows])

        def get(self, **lookups):
            found = super().get(**lookups)
            found.claim_version = "v"
            return found
    table(patch, module.Reservation, reservation, kind=Claimable)
    photo = row(1, object_key="k", consumption_state="unconsumed")
    table(patch, evidence.EvidencePhoto, *([photo] if finalization else []))
    table(patch, evidence.EvidenceUploadFinalization, *([finalization] if finalization else []))
    class Sidecars(Rows):
        def get_or_create(self, **lookups):
            return None, True
    table(patch, evidence.EvidenceObjectRetentionState, kind=Sidecars)
    return module


def _reservation(case, expires, next_attempt=None, cleaning=False):
    return row(1, makerspace_id=2, object_key="k", cleaning=cleaning, next_attempt_at=next_attempt, expires_at=expires,
               storage_endpoint="", converted=True, staging_key="s", bucket="b", released=False, final_bucket="b", final_key="f")


def upload_claim(invoke, case, patch):
    from django.conf import settings
    from apps.evidence.models import EvidencePhoto
    patch.setattr(settings, "AWS_S3_ENDPOINT_URL", "")
    patch.setattr(settings, "EVIDENCE_URL_TTL_SECONDS", 600)
    for step, taken in zip(STEPS, (True, True, False)):
        held = _reservation(case, case.now + step)
        _claim_world(case, patch, held)
        assert (invoke(1, now=case.now, cancel=False) is not None) is taken, (case.name, "expiry", step)
        if taken:
            assert held.next_attempt_at == case.now + timedelta(minutes=720) and held.cleaning
    for step, over in zip(STEPS, (True, True, False)):
        held = _reservation(case, case.now - DAY, case.now + step, cleaning=True)
        _claim_world(case, patch, held)
        assert (invoke(1, now=case.now, cancel=False) is not None) is over, (case.name, "lease", step)
    for step, stale in zip(STEPS, (True, True, False)):
        finalization = row(4, evidence=None, status="promoting", updated_at=case.now - timedelta(seconds=600) + step,
                           claim_token="t")
        held = _reservation(case, case.now - DAY)
        held.converted = False
        _claim_world(case, patch, held, finalization)
        finalization.evidence = EvidencePhoto.objects.rows[0]
        claim = invoke(1, now=case.now, cancel=False)
        assert (claim is not None) is stale, (case.name, "promoter", step)


def upload_finished(invoke, case, patch):
    from apps.makerspaces import storage_reservation_uploads as module, storage_reservations
    no_db(patch)
    patch.setattr(module, "_lock_space", lambda pk, **_more: "space")
    patch.setattr(module, "record", nothing)
    held = row(1, released=True, cleaning=True, proven_address="x", expires_at=None, next_attempt_at=case.now)
    patch.setattr(storage_reservations, "claimed_receipt", lambda receipt, version: held)
    invoke(NS(makerspace_id=2), "v", case.now)
    assert held.expires_at == case.now + timedelta(minutes=module.RECHECK_MINUTES), case.name
    assert held.next_attempt_at is None


def cleanup_clock(invoke, case, patch):
    from apps.makerspaces import storage_reservation_uploads as module
    freeze(case, patch)
    seen = []
    patch.setattr(module, "_claim_upload", lambda pk, now, **kw: seen.append(now))
    assert invoke(1) is False and invoke(1, now=case.now - EDGE) is False
    assert seen == [case.now, case.now - EDGE], (case.name, seen)


def _counted(patch):
    from apps.makerspaces import usage_snapshot_grouped as module
    patch.setattr(module, "_grouped", lambda rows, **kw: [r.pk for r in rows])
    return module


def live_bookings(invoke, case, patch):
    from apps.bookings.models import Booking
    freeze(case, patch)
    _counted(patch)
    booked = lambda pk, ends, space=1: row(pk, space=NS(makerspace_id=space), status=Booking.Status.CONFIRMED,
                                          ends_at=ends)
    table(patch, Booking, *[booked(i, case.now + step) for i, step in enumerate(STEPS)],
          booked(9, case.now + DAY, 8))
    assert invoke([NS(pk=1)]) == [2], case.name


def live_events(invoke, case, patch):
    from apps.events.models import Event
    freeze(case, patch)
    _counted(patch)
    event = lambda pk, ends, space=1: row(pk, makerspace_id=space, status=Event.Status.PUBLISHED, ends_at=ends)
    table(patch, Event, *[event(i, case.now + step) for i, step in enumerate(STEPS)], event(9, case.now + DAY, 8))
    assert invoke([NS(pk=1)]) == [1, 2], case.name


def todays_rows(invoke, case, patch):
    freeze(case, patch)
    space = case.space()
    days = [case.date - DAY, case.date, case.date + DAY]
    model = NS(objects=Rows(*[row(i, makerspace_id=space.pk, day=day, n=i) for i, day in enumerate(days)],
                            row(9, makerspace_id=8, day=case.date, n=9)))
    assert list(invoke(model, [space], "n")) == [(space.pk, case.date, 1)], case.name


def month_requests(invoke, case, patch):
    from apps.machines import printer_capabilities
    from apps.machines.models import MachineServiceRequest
    freeze(case, patch)
    _counted(patch)
    patch.setattr(printer_capabilities, "resolve_global_printer_type", lambda: "printer")
    now = case.now
    start = datetime(now.year, now.month, 1, tzinfo=UTC)
    end = datetime(now.year + (now.month == 12), now.month % 12 + 1, 1, tzinfo=UTC)
    asked = lambda pk, at, space=1: row(pk, makerspace_id=space, created_at=at, queue=NS(machine_type="printer"),
                                       bucket=None)
    table(patch, MachineServiceRequest, *[asked(i, at) for i, at in enumerate(
        (start - EDGE, start, end - EDGE, end))], asked(9, start, 8))
    assert invoke([NS(pk=1)]) == [1, 2], case.name


def open_invitations(invoke, case, patch):
    from apps.makerspaces import views_guest_passes as module
    freeze(case, patch)
    seen = []
    patch.setattr(module, "_space", lambda user, pk, *_rest, **_named: "space")
    patch.setattr(module, "open_invites", lambda user, space, now: seen.append(now) or Rows())
    patch.setattr(module, "SponsorInviteSerializer", lambda rows=None, many=None: NS(data=[]))
    assert invoke(None, NS(user=None), 1).data == [] and seen == [case.now], (case.name, seen)


def reminder_cooldown(invoke, case, patch):
    from apps.makerspaces import waiver_services as module
    from apps.operations import durable_dispatch
    freeze(case, patch)
    no_db(patch)
    space = NS(pk=1)
    patch.setattr(module, "lock_makerspace", lambda pk, **kw: space)
    table(patch, module.MakerspaceWaiver, row(1, makerspace=space, is_active=True, version="v"))
    patch.setattr(module, "unsigned_members", lambda *a: Rows(1, 2))
    patch.setattr(module, "audit", NS(record=lambda *a, **k: NS(pk=9)))
    patch.setattr(module, "_announce", nothing)
    patch.setattr(durable_dispatch, "resident_delivery", lambda: False)
    floor = case.now - timedelta(hours=24)
    reminded = lambda pk, at, space: row(pk, makerspace=space, action="makerspace.waiver_reminded", created_at=at)
    for step, soon in zip(STEPS, (False, False, True)):
        table(patch, module.AuditLog, reminded(1, floor + step, space), reminded(2, case.now, "other"))
        if soon:
            with pytest.raises(module.ReminderTooSoon):
                invoke("staff", NS(pk=1))
        else:
            assert invoke("staff", NS(pk=1))[1] == 2, (case.name, step)


_U, _G = "makerspaces.storage_reservation_uploads", "makerspaces.usage_snapshot_grouped"
_O = "makerspaces.purge_object_receipts"
CASES = dict((
    case_of("makerspaces.notifications_l4", "_data_export_eligible", export_ready),
    case_of(_O, "_keep", kept_receipt),
    case_of(_O, "_try_later", later_receipt),
    case_of(_O, "record_released_files", released_files),
    case_of("makerspaces.storage_reservation_cleanup", "_back_off", backed_off),
    case_of(_U, "_claim_upload", upload_claim),
    case_of(_U, "_finish_upload", upload_finished),
    case_of(_U, "cleanup_upload", cleanup_clock),
    case_of(_G, "_bookings", live_bookings),
    case_of(_G, "_events", live_events),
    case_of(_G, "_local_day_rows", todays_rows),
    case_of(_G, "_print_requests", month_requests),
    case_of("makerspaces.views_guest_passes", "SponsoredInvitesView.get", open_invitations),
    case_of("makerspaces.waiver_services", "remind_unsigned", reminder_cooldown),
))
