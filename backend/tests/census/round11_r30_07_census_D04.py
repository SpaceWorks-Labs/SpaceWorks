"""Round 30 shard 07 (decisions 627, 760, 1012): event website asset sweep, workshop machine booking link and the venue-booking decision read, on the suites' own worlds.

* ``website_asset_cleanup.collect_unattached``  (``tests/public_pages/test_l1b_event_assets.py`` recipe: real uploaded ``EventPageAsset`` with an in-memory store; asset rows are immutable, so the CLOCK is moved)
  an unreferenced asset is swept from ``created_at + 24 h`` (ELAPSED hours, inclusive: one microsecond earlier it survives)
* ``machine_booking_links.link_machine_booking``  (``tests/events/test_event_workshop_machines.py`` world: instant machine time, certification off) a booking can be linked until it ENDS: refused
  ``not_linkable`` at ``ends_at`` and after, linked one microsecond before
* ``views_booking_decision.EventBookingDecisionView.get``  (``tests/events/test_booking_decision_visibility_and_series.py`` ``sources`` + a real decision row) ``coverage`` is ``covers`` iff
  ``booking.starts_at <= event.starts_at`` and ``event.ends_at <= booking.ends_at`` (both edges inclusive), ``sync`` is ``matched`` only on equal instants, and the reservation turns ``historical`` /
  ``unavailable`` exactly at the booking end
"""
from datetime import timedelta
from uuid import uuid4

from django.conf import settings as django_settings

from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

HOUR = timedelta(hours=1)


def _store(patch):
    from apps.makerspaces import limits, website_assets
    objects = {}
    patch.setattr(limits, "is_self_host", lambda: False)
    patch.setattr(limits, "resource_limit", lambda *args: 100_000)
    patch.setattr(website_assets, "_put", lambda name, value, mime: objects.update({name: value}))
    patch.setattr(website_assets, "object_size", lambda name: len(objects[name]) if name in objects else None)
    patch.setattr(website_assets, "copy_object", lambda src, dst: objects.update({dst: objects[src]}))
    patch.setattr(website_assets, "delete_object", lambda name: (objects.pop(name, None), True)[1])
    return objects


def collect(case, patch):
    from apps.events.models_website import EventPageAsset
    from apps.events.services_website_assets import upload_asset
    from apps.events.website_asset_cleanup import collect_unattached
    from tests.events.collab_helpers import make_staff
    from tests.events.ticketing_helpers import event_space, open_event
    from tests.public_pages.test_l1_assets import picture
    patch.setattr(django_settings, "INFRA_HOSTS", ["testserver", "localhost"], raising=False)
    patch.setattr(django_settings, "PUBLIC_APP_BASE_URL", "http://testserver", raising=False)
    _store(patch)
    space = event_space("r30c-" + uuid4().hex[:10])
    space.enabled_features += ["events.website"]
    space.save(update_fields=["enabled_features"])
    staff, event = make_staff(space), open_event(space)
    asset = upload_asset(event, actor=staff, file=picture(), alt_text="Workbench")
    born = EventPageAsset.objects.get(pk=asset.pk).created_at
    for at, removed in ((born + 24 * HOUR - EDGE, 0), (born + 24 * HOUR, 1)):
        freeze(patch, at)
        assert collect_unattached(asset.page_id) == removed, (case.name, at)
        assert EventPageAsset.objects.filter(pk=asset.pk).exists() is (not removed), (case.name, at)


def link(case, patch):
    from apps.events.machine_booking_links import WorkshopMachineConflict, link_machine_booking
    from apps.events.models_machine_booking_link import EventMachineBookingLink
    from tests.encryption.conftest import enabled_encryption
    from tests.events.test_event_workshop_machines import book, world
    maker, staff, member, event, _kinds, times = world("r30l-" + uuid4().hex[:8])
    booking = book(times[0], member, event)
    for at, linked in ((booking.ends_at, False), (booking.ends_at + EDGE, False), (booking.ends_at - EDGE, True)):
        freeze(patch, at)
        try:
            with enabled_encryption():
                row, replayed = link_machine_booking(staff, maker, event.pk, booking_id=booking.pk)
            got = (True, replayed)
        except WorkshopMachineConflict as error:
            assert error.detail["code"] == "not_linkable", (case.name, at, error.detail)
            got = (False, None)
        assert got == ((True, False) if linked else (False, None)), (case.name, at, got)
        assert EventMachineBookingLink.objects.filter(booking_id=booking.pk, unlinked_at__isnull=True).exists() is linked, (case.name, at)


def decision(case, patch):
    from types import SimpleNamespace
    from apps.bookings.models import Booking
    from apps.events import booking_decision_service as service
    from apps.events import views_booking_decision as view
    from apps.events.models import Event
    from tests.encryption.conftest import enabled_encryption
    from tests.events.test_booking_decision_visibility_and_series import sources
    maker, staff, event, _room, booking, kwargs = sources("r30d-" + uuid4().hex[:8])
    with enabled_encryption():
        service.create_decision(staff, maker, event.pk, **kwargs)
    start, finish = case.bounds[1], case.bounds[1] + HOUR
    Event.objects.filter(pk=event.pk).update(starts_at=start, ends_at=finish)
    windows = (((start, finish), "covers", "matched"), ((start + EDGE, finish), "not_covered", "different"),
               ((start, finish - EDGE), "not_covered", "different"), ((start - EDGE, finish + EDGE), "covers", "different"))
    freeze(patch, start - HOUR)

    def read():
        with enabled_encryption():
            return view.EventBookingDecisionView().get(SimpleNamespace(user=staff), maker.pk, event.pk).data
    for (booked_start, booked_end), coverage, sync in windows:
        Booking.objects.filter(pk=booking.pk).update(starts_at=booked_start, ends_at=booked_end)
        data = read()
        assert (data["state"], data["coverage"], data["sync"]) == ("linked", coverage, sync), (case.name, booked_start, booked_end, data)
    Booking.objects.filter(pk=booking.pk).update(starts_at=start, ends_at=finish)
    status = Booking.objects.get(pk=booking.pk).status
    for at, wanted in ((finish - EDGE, status), (finish, "historical" if status == "confirmed" else "unavailable")):
        freeze(patch, at)
        assert read()["reservation_state"] == wanted, (case.name, at, status)


CASES = {
    key("events.website_asset_cleanup", "collect_unattached"): collect,
    key("events.machine_booking_links", "link_machine_booking"): link,
    key("events.views_booking_decision", "EventBookingDecisionView.get"): decision,
}
TRANSACTIONAL_CASES = set(CASES)
