"""Decision 2080: the quota counters of `limits_usage._COUNTERS`, one aggregate query per key for many spaces.

Each function returns ``{makerspace_id: used}`` with exactly the filters of its single-space twin in
`limits_usage`; a space with no rows is absent (read it as 0). Every `_COUNTERS` key is grouped here.
What stays per space in `usage_snapshot` is the NEW-family usage (`used_of`, `amount_usage`), counted only
for a key that space limits; the hosting types and plan assignments are memoised for the whole build
(`managed_hosting.availability.hosting_rows_snapshot`).
"""
from datetime import UTC, datetime
from functools import reduce
from operator import or_

from django.db.models import Count, Q, Sum
from django.utils import timezone

from apps.accounts.staff_identity import person_q


def _grouped(rows, field="makerspace_id", value=None):
    value = value or Count("pk")
    return dict(rows.order_by().values(field).annotate(n=value).values_list(field, "n"))


def _ids(spaces):
    return [space.pk for space in spaces]


def _products(spaces):
    from apps.inventory.models import InventoryProduct
    return _grouped(InventoryProduct.objects.filter(makerspace_id__in=_ids(spaces), is_archived=False))


def _assets(spaces):
    from apps.inventory.models import InventoryAsset
    return _grouped(InventoryAsset.objects.filter(makerspace_id__in=_ids(spaces), product__is_archived=False)
                    .exclude(status=InventoryAsset.Status.RETIRED))


def _machines(spaces):
    from apps.machines.models import Machine
    return _grouped(Machine.objects.filter(makerspace_id__in=_ids(spaces), is_active=True))


def _events(spaces):
    from apps.events.models import Event
    return _grouped(Event.objects.filter(makerspace_id__in=_ids(spaces), status=Event.Status.PUBLISHED,
                                         ends_at__gte=timezone.now()))


def _bookings(spaces):
    from apps.bookings.models import Booking
    return _grouped(Booking.objects.filter(
        space__makerspace_id__in=_ids(spaces), status__in=(Booking.Status.PENDING, Booking.Status.CONFIRMED),
        ends_at__gt=timezone.now()), field="space__makerspace_id")


def _staff(spaces):
    from apps.makerspaces.models import MakerspaceMembership
    return _grouped(MakerspaceMembership.staff_tracks.filter(person_q("user__"), makerspace_id__in=_ids(spaces)))


def _members(spaces):
    from apps.accounts.models import User
    from apps.makerspaces.models import MakerspaceMembership
    return _grouped(MakerspaceMembership.objects.filter(
        person_q("user__"), makerspace_id__in=_ids(spaces), status="active", user__is_active=True,
        user__access_status=User.AccessStatus.ACTIVE))


def _api_clients(spaces):
    from apps.apiclients.models import ApiClient
    return _grouped(ApiClient.objects.filter(makerspace_id__in=_ids(spaces), is_active=True))


def _data_exports(spaces):
    from apps.data_export.models import DataExportJob
    return _grouped(DataExportJob.objects.filter(
        makerspace_id__in=_ids(spaces), status__in=(DataExportJob.Status.PENDING, DataExportJob.Status.RUNNING)))


def _print_requests(spaces):
    from apps.machines.models import MachineServiceRequest
    from apps.machines.printer_capabilities import resolve_global_printer_type
    now = timezone.now()
    start = datetime(now.year, now.month, 1, tzinfo=UTC)
    end = datetime(now.year + 1, 1, 1, tzinfo=UTC) if now.month == 12 else datetime(now.year, now.month + 1, 1, tzinfo=UTC)
    printer_type = resolve_global_printer_type()
    if printer_type is None:
        return {}
    return _grouped(MachineServiceRequest.objects.filter(
        Q(queue__machine_type=printer_type) | Q(bucket__machine__machine_type=printer_type),
        makerspace_id__in=_ids(spaces), created_at__gte=start, created_at__lt=end))


def _machine_service_open(spaces):
    from apps.machines.models import MachineServiceRequest
    status = MachineServiceRequest.Status
    return _grouped(MachineServiceRequest.objects.filter(
        makerspace_id__in=_ids(spaces), status__in=(status.PENDING, status.ACCEPTED, status.IN_PROGRESS)))


def _today_q(spaces):
    """Each space's own local day (decision 627), OR-ed into one predicate."""
    from apps.makerspaces.limits_usage import _local_day_bounds_for
    return reduce(or_, (Q(makerspace_id=space.pk, created_at__gte=bounds[0], created_at__lt=bounds[1])
                        for space in spaces for bounds in [_local_day_bounds_for(space)]))


def _machine_service_submit(spaces):
    from apps.machines.models import MachineServiceRequest
    if not spaces:
        return {}
    return _grouped(MachineServiceRequest.objects.filter(_today_q(spaces)))


def _guest_passes(spaces):
    from apps.makerspaces.guest_pass_invites import counted_for_limit
    if not spaces:
        return {}
    passes, invitations = (_grouped(rows) for rows in counted_for_limit(_today_q(spaces)))
    return {pk: passes.get(pk, 0) + invitations.get(pk, 0) for pk in {*passes, *invitations}}


def _storage(spaces):
    from apps.events.submissions.models_assets import EventAssetObligation
    from .models_page_cleanup import PublicPageObjectCleanup
    from .models_storage_reservations import StorageQuotaReservation
    ids = _ids(spaces)
    # `storage_events_programme.accounted_bytes`: reserved plus charged event-pool bytes.
    obligations = EventAssetObligation.objects.filter(makerspace_id_snapshot__in=ids)
    held = _grouped(obligations, field="makerspace_id_snapshot", value=Sum("reserved_bytes"))
    charged = _grouped(obligations, field="makerspace_id_snapshot", value=Sum("charged_bytes"))
    pending = _grouped(PublicPageObjectCleanup.objects.filter(
        owner_kind="event", owner_id__in=ids, storage_accounted=False, completed_at__isnull=True),
        field="owner_id", value=Sum("size_bytes"))
    reserved = _grouped(StorageQuotaReservation.objects.filter(makerspace_id__in=ids, converted=False, released=False,
                                                                  proven_address=""),  # as `reserved_bytes`
                        value=Sum("size_bytes"))
    return {space.pk: max(0, space.storage_bytes_used - (held.get(space.pk) or 0) - (charged.get(space.pk) or 0))
            + (pending.get(space.pk) or 0) + (reserved.get(space.pk) or 0) for space in spaces}


def _local_day_rows(model, spaces, *fields):
    from apps.makerspaces.local_time import to_local
    now = timezone.now()
    days = {space.pk: to_local(space, now).date() for space in spaces}
    rows = model.objects.filter(makerspace_id__in=list(days), day__in=set(days.values())).values_list(
        "makerspace_id", "day", *fields)
    return [row for row in rows if days[row[0]] == row[1]]


def _emails(spaces):
    from apps.integrations.models import DailyEmailCounter
    result = {}
    for space_id, _day, count in _local_day_rows(DailyEmailCounter, spaces, "count"):
        result.setdefault(space_id, count or 0)
    return result


def notification_counts(spaces):
    """``{makerspace_id: {channel: count}}`` for each space's local today (one query)."""
    from apps.integrations.models import DailyNotificationCounter
    result = {}
    for space_id, _day, channel, count in _local_day_rows(DailyNotificationCounter, spaces, "channel", "count"):
        result.setdefault(space_id, {})[channel] = count
    return result


GROUPED_COUNTERS = {
    "products": _products, "assets": _assets, "machines": _machines, "events": _events, "bookings": _bookings,
    "staff": _staff, "members": _members, "api_clients": _api_clients, "print": _print_requests,
    "machine_service_open": _machine_service_open, "machine_service_submit": _machine_service_submit,
    "data_exports": _data_exports, "guest_passes": _guest_passes, "storage": _storage, "email": _emails,
}
