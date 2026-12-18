"""Round 22B shard 04 (decisions 627, 760): more operations report builders, one ``window_case`` table.

Each entry names a persisted model and the instant column its report filters on; the maker stores ONE row at each of the four probe
instants and the real builder must change its output exactly for the rows inside ``[start, end)`` (overlap rows: see shard 01).

* presence activity / top visitors   ``PresenceSession.started_at``
* machine service / machine jobs     ``ServiceRequest.created_at``
* incidents register                 ``Incident.occurred_at``
* organization cohorts               ``OrganizationInvitation`` / ``OrganizationMembership`` ``created_at`` (per organization, never per space)
* guest passes export                ``GuestPass.valid_from``
* communications ledgers / health    ``EmailLog.created_at`` (the ledger gets the local window, as the health builder passes it)
* booking trend / health / arrival counts   booking overlap on a per-probe bookable space
"""
from tests.census.round11_r22b_world_census_D04 import ENDS_AFTER, HALF_OPEN, STARTS_BEFORE, window_case, fill
from tests.census.round11_r22b_01_census_D04 import booking_ends, booking_starts, rooms
from tests.census.round11_r5_world_census_D04 import make
from tests.census.round11_r8_world_census_D04 import new_user
from tests.census.scenarios_census_D04 import EDGE, key


def stored(model_path, field, **extra):
    build = make(model_path, field, **extra)
    return lambda tenant, at, i: build(tenant, at)


def queue(tenant):
    from apps.machines.models import ServiceQueue
    from apps.machines.models import MachineType
    kind = fill(MachineType, tenant.ctx, makerspace=tenant.space, name="Census type")  # a built-in type must be global, ours is the space's
    tenant.queue = fill(ServiceQueue, tenant.ctx, makerspace=tenant.space, name="Census queue", machine_type=kind)


def incident_register(tenant):
    """The register is a feature of the space and readable only by an authorised actor (round 26B world fix)."""
    space = tenant.space
    space.enabled_features = list(set(space.enabled_features) | {"safety.incidents"})
    space.save(update_fields=["enabled_features"])


def as_staff(invoke, tenant, window):
    return invoke(tenant.space.pk, date_range=window, actor=tenant.actor)


def organization(tenant):
    from apps.organizations.models import Organization
    tenant.org = fill(Organization, tenant.ctx, name="Census org")


def cohorts(invoke, tenant, window):
    return invoke(tenant.org.pk, window, "day")


def by_range(invoke, tenant, window):
    return invoke(tenant.space.pk, date_range=window)


def ledger(invoke, tenant, window):
    return invoke(tenant.space, "day", window)


def booking_health(invoke, tenant, window):
    from django.utils import timezone
    return invoke([tenant.space.pk], window, timezone.now())


def arrival_counts(invoke, tenant, window):
    from apps.operations.report_types import ReportResult
    stub = ReportResult(("space_id",), [{"space_id": tenant.rooms[0].pk}], {})
    return invoke(stub, makerspace_id=tenant.space.pk, space_id=tenant.rooms[0].pk, date_range=window)


def one_room_booking(tenant, at, i):
    """The arrival extension counts ONE resource, so every probe books room 0 for one microsecond: ``[at, at + 1us)`` overlaps
    ``[start, end)`` exactly when ``start <= at < end`` (it ends AT ``start`` for the probe one microsecond before)."""
    from apps.bookings.models import Booking
    return Booking.objects.create(space=tenant.rooms[0], member=tenant.actor, name="Census", email="census@example.test",
                                  phone="1", starts_at=at, ends_at=at + EDGE)


REQUEST = "apps.machines.models.MachineServiceRequest"


def _case(module, name, call, makers, **options):
    operation = key(module, name)
    return operation, window_case(operation, call, makers, **options)


CASES = dict([
    _case("operations.reports_machine_service_v2", "build_machine_service", by_range,
          ((stored(REQUEST, "created_at", queue=lambda tenant, value: tenant.queue), HALF_OPEN),), setup=queue),
    _case("operations.reports_completeness_ops", "build_machine_jobs", by_range,
          ((stored(REQUEST, "created_at", queue=lambda tenant, value: tenant.queue), HALF_OPEN),), setup=queue),
    _case("operations.reports_completeness_ops", "build_incidents_register", as_staff,
          ((stored("apps.maintenance.incidents.models.Incident", "occurred_at"), HALF_OPEN),), setup=incident_register),
    _case("operations.reports_completeness_people", "build_guest_passes_export", by_range,
          ((stored("apps.makerspaces.models.GuestPass", "valid_from", holder=lambda t, v: new_user()), HALF_OPEN),)),
    _case("operations.reports_communications_ledgers", "ledger_rows", ledger,
          ((stored("apps.integrations.models_email.EmailLog", "created_at"), HALF_OPEN),)),
    _case("operations.reports_j_organizations", "_cohorts", cohorts,
          ((stored("apps.organizations.models.OrganizationInvitation", "created_at", organization=lambda t, v: t.org), HALF_OPEN),
           (stored("apps.organizations.models.OrganizationMembership", "created_at", organization=lambda t, v: t.org,
                  user=lambda t, v: new_user()), HALF_OPEN)),
          setup=organization),
    _case("operations.reports_booking_trends", "build_utilization_trend", by_range,
          ((booking_starts, STARTS_BEFORE), (booking_ends, ENDS_AFTER)), setup=rooms),
    _case("operations.reports_health", "_booking_rows", booking_health,
          ((booking_starts, STARTS_BEFORE), (booking_ends, ENDS_AFTER)), setup=rooms),
    _case("operations.reports_booking_resources", "extend_with_booking_arrival_counts", arrival_counts,
          ((one_room_booking, HALF_OPEN),), setup=rooms),
])
DATABASE_CASES = set(CASES)
