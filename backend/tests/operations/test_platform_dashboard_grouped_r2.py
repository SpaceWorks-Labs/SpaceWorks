"""line-operations-01-r2 F1 (decision 2080) and r3 F1: a cold platform dashboard costs the same queries for 2 or 6 spaces, hosting off or on."""
import pytest
from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.makerspaces.models import Makerspace
from apps.makerspaces.usage_snapshot import usage_snapshot, usage_snapshots
from apps.operations.platform_dashboard import build_platform_dashboard
from tests.return_helpers import make_member, make_product, make_space, make_user

pytestmark = pytest.mark.django_db


def _spaces(prefix, count):
    spaces = []
    for index in range(count):
        space = make_space(f"{prefix}-{index}")
        make_product(space, name=f"Product {index}")
        make_member(f"{prefix}-member-{index}", space)
        spaces.append(space)
    return spaces


def _cold_dashboard_queries():
    cache.clear()
    with CaptureQueriesContext(connection) as queries:
        build_platform_dashboard()
    return len(queries.captured_queries)


def test_grouped_snapshot_matches_the_single_space_snapshot():
    spaces = _spaces("grouped-usage-equal", 2)
    Makerspace.objects.filter(pk=spaces[0].pk).update(storage_bytes_used=1234)
    spaces = list(Makerspace.objects.filter(pk__in=[space.pk for space in spaces]).order_by("pk"))
    grouped = usage_snapshots(spaces)
    for space in spaces:
        assert grouped[space.pk] == usage_snapshot(space)


def test_cold_dashboard_query_count_does_not_grow_with_spaces():
    _spaces("grouped-usage-two", 2)
    _cold_dashboard_queries()  # warm per-process caches (registry, platform defaults)
    two = _cold_dashboard_queries()
    _spaces("grouped-usage-six", 4)
    six = _cold_dashboard_queries()
    assert six == two


# line-operations-01-r3 F1: the same with hosting on, every second space hosted with a plan, and every
# grouped counter non-zero, so the limit lookups (hosting type, plan) are measured too.
PLAN_LIMITS = {"products": 50, "assets": 40, "telegram": 30}


def _seed_counters(space, index):
    from datetime import timedelta

    from django.utils import timezone

    from apps.apiclients.models import ApiClient
    from apps.bookings.models import BookableSpace, Booking
    from apps.data_export.models import DataExportJob
    from apps.events.models import Event
    from apps.integrations.models import DailyEmailCounter, DailyNotificationCounter
    from apps.inventory.models import InventoryAsset
    from apps.machines.models import MachineServiceRequest, ServiceBucket
    from apps.makerspaces.local_time import to_local
    from apps.makerspaces.models import GuestPass
    from tests.test_warranty import make_machine

    now = timezone.now()
    today = to_local(space, now).date()
    product = make_product(space, name=f"Hosted product {index}")
    InventoryAsset.objects.create(makerspace=space, product=product, asset_tag=f"R3-{space.pk}-{index}")
    person = make_member(f"{space.slug}-staff", space)
    machine = make_machine(space)
    Event.objects.create(makerspace=space, title="Future", status=Event.Status.PUBLISHED,
                         starts_at=now + timedelta(days=1), ends_at=now + timedelta(days=1, hours=2))
    room = BookableSpace.objects.create(makerspace=space, name="Room")
    Booking.objects.create(space=room, name="Member", email=f"{space.slug}@example.test", status=Booking.Status.PENDING,
                           starts_at=now + timedelta(days=2), ends_at=now + timedelta(days=2, hours=1))
    ApiClient.objects.create(makerspace=space, label="Client", client_id=f"ck_r3_{space.pk}",
                             secret_encrypted=b"x", is_active=True)
    DataExportJob.objects.create(makerspace=space, requested_by=person, fidelity="REDACTED",
                                 status=DataExportJob.Status.RUNNING, object_key=f"data-exports/{space.pk}/r3.zip",
                                 deadline_at=now + timedelta(minutes=5), expires_at=now + timedelta(days=1))
    bucket = ServiceBucket.objects.create(machine=machine, name="Queue r3")
    MachineServiceRequest.objects.create(makerspace=space, bucket=bucket, assigned_machine=machine,
                                         requester=person, member=person, title="Open today")
    GuestPass.objects.create(makerspace=space, holder=make_user(f"{space.slug}-guest"), kind=GuestPass.Kind.DAY,
                             valid_from=now, valid_until=now + timedelta(minutes=1), pass_date=today)
    DailyEmailCounter.objects.create(makerspace=space, day=today, count=3)
    DailyNotificationCounter.objects.create(makerspace=space, channel="telegram", day=today, count=2)
    Makerspace.objects.filter(pk=space.pk).update(storage_bytes_used=1000 + index)


def _hosted_spaces(prefix, count, start=0):
    from apps.managed_hosting.models import HostingPlan, SpacePlanAssignment
    from apps.managed_hosting.models_hosting_type import SpaceHostingType

    plan, _ = HostingPlan.objects.get_or_create(key="r3-plan", defaults={"name": "R3 plan", "limits": PLAN_LIMITS})
    spaces = []
    for index in range(start, start + count):
        space = make_space(f"{prefix}-{index}")
        hosted = index % 2 == 0
        SpaceHostingType.objects.create(makerspace=space, hosting_type="hosted" if hosted else "own")
        if hosted:
            SpacePlanAssignment.objects.create(makerspace=space, plan=plan)
        _seed_counters(space, index)
        spaces.append(space)
    return spaces


@pytest.fixture
def hosting_on(settings):
    settings.PLATFORM_DOMAIN_SUFFIX = "spaces.test"
    settings.MANAGED_PLANS_ENABLED = True


def _by_key(snapshot):
    return {row["key"]: row for row in snapshot["resources"]}


GROUPED_KEYS = ("products", "assets", "machines", "events", "bookings", "staff", "api_clients", "print",
                "machine_service_open", "machine_service_submit", "data_exports", "guest_passes", "storage",
                "email", "telegram")


def test_grouped_snapshot_matches_with_hosting_on_and_non_zero_counters(hosting_on):
    ids = [space.pk for space in _hosted_spaces("grouped-hosted-equal", 4)]
    spaces = list(Makerspace.objects.filter(pk__in=ids).order_by("pk"))
    grouped = usage_snapshots(spaces)
    for index, space in enumerate(spaces):
        single = usage_snapshot(space)
        assert grouped[space.pk] == single
        rows = _by_key(single)
        assert all(rows[key]["used"] for key in GROUPED_KEYS), {key: rows[key]["used"] for key in GROUPED_KEYS}
        # The hosted spaces really read their plan (override > plan > platform default); own spaces have none.
        expected = PLAN_LIMITS if index % 2 == 0 else dict.fromkeys(PLAN_LIMITS)
        assert {key: rows[key]["limit"] for key in PLAN_LIMITS} == expected


def test_cold_dashboard_query_count_does_not_grow_with_hosted_spaces(hosting_on):
    _hosted_spaces("grouped-hosted", 2)
    _cold_dashboard_queries()  # warm per-process caches (registry, platform defaults)
    two = _cold_dashboard_queries()
    _hosted_spaces("grouped-hosted", 4, start=2)
    six = _cold_dashboard_queries()
    assert six == two
