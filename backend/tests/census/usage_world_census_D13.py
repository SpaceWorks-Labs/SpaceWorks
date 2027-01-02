"""World, observation and structural fingerprints for the platform-usage reader (round 9, group 2).

`build_platform_usage` reads one module switch per metric. The world holds one retained row per metric a
key controls; the observation is which of those metrics the real builder emits for the tenant.
"""
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

from django.utils import timezone

USAGE_READER = ('apps/operations/reports_platform_usage.py', 'build_platform_usage')
USAGE_PATH = USAGE_READER[0]

# The metric each key's own line controls (module_adoption, line 58, is observed for every key).
METRICS = {
    'member_accounts': ('member_growth',),
    'request_workflow': ('loans', 'borrowed_hardware'),
    'bookings': ('bookings',),
    'machines': ('booked_machine_hours', 'manual_machine_hours'),
    'machine_service': ('service_machine_hours',),
    'events': ('event_registrations',),
    'devices': ('device_adoption',),
    'mobile': ('app_registrations', 'active_app_sessions'),
}
EXTRA_MODULES = {'machines': {'bookings'}, 'machine_service': {'machines'}}

_SOURCE = (Path(__file__).resolve().parents[2] / USAGE_PATH).read_text(encoding='utf-8').splitlines()


def line_of(text):
    """The one line of the builder whose stripped text is `text` (located by source, never hard-coded)."""
    found = [number for number, line in enumerate(_SOURCE, 1) if line.strip() == text]
    assert len(found) == 1, (text, 'the builder no longer has exactly one such line', found)
    return found[0]


ADOPTION_TEXT = 'if module_enabled(space, module.key) and module_available(module.key):'
MEMBER_TEXT = 'if module_enabled(space, "member_accounts") or module_enabled(space, "membership"):'
LOANS_TEXT = 'if any(module_enabled(space, key) for key in ("request_workflow", "guest_handover", "public_inventory")):'
MOBILE_TEXTS = ('if module_enabled(space, "mobile"):',
                'visible_mobile = [s.pk for s in spaces if module_enabled(s, "mobile")]',
                'if not module_available("mobile"):')
ADOPTION_LINE = line_of(ADOPTION_TEXT)
MEMBER_LINE = line_of(MEMBER_TEXT)
LOANS_LINE = line_of(LOANS_TEXT)
SESSIONS_LINE = line_of(MOBILE_TEXTS[2])

# Line -> exact source text. A later edit that rewrites a short-circuit turns the structural test red.
FINGERPRINTS = {MEMBER_LINE: MEMBER_TEXT, LOANS_LINE: LOANS_TEXT}
# Operands a reader can never evaluate independently of the first operand (reasons in the structural test).
EXCLUDED_LINES = {'guest_handover': {LOANS_LINE}, 'public_inventory': {LOANS_LINE}, 'membership': {MEMBER_LINE}}


def usage_keys():
    """Every upstream key the discovery found the platform-usage builder reading."""
    from tests.census.links_census_D13 import gate_sites
    return sorted({key for (_, key), rows in gate_sites().items()
                   for path, function, _ in rows if (path, function) == USAGE_READER})


def required_lines(key):
    """The discovered lines of `key` the cycle must execute (None means all of them)."""
    return None if key not in EXCLUDED_LINES else {
        line for line in key_lines(key) if line not in EXCLUDED_LINES[key]}


def key_lines(key):
    from tests.census.links_census_D13 import gate_sites
    return {line for (_, upstream), rows in gate_sites().items() if upstream == key
            for path, function, line in rows if (path, function) == USAGE_READER}


def actor():
    from apps.accounts.models import User
    return User.objects.get(username='d13-settings-root')


def build_rows(space):
    from apps.operations.platform_scope import _platform_context_for_view
    from apps.operations.reports_platform_usage import build_platform_usage
    context = _platform_context_for_view(SimpleNamespace(user=actor()))
    return [row for row in build_platform_usage(platform_context=context, limit=None).records
            if row['makerspace_id'] == space.pk]


def probe(key, space):
    """(is the key adopted, then whether each metric the key controls was emitted)."""
    rows = build_rows(space)
    adopted = any(r['metric'] == 'module_adoption' and r['entity_id'] == key for r in rows)
    return (adopted,) + tuple(any(r['metric'] == metric for r in rows) for metric in METRICS.get(key, ()))


def usage_world(key):
    from tests.census.switches_census_D13 import world
    space = world(('d13-usage-' + key.replace('_', '-'))[:50], {key} | EXTRA_MODULES.get(key, set()))
    seed(space, key)
    return space


def person(name):
    from apps.accounts.models import User
    from tests.return_helpers import make_user
    return make_user(name, access_status=User.AccessStatus.ACTIVE)


def machine(space):
    from apps.machines.models import Machine, MachineType
    kind = MachineType.objects.create(makerspace=space, name='d13-usage', slug='d13-usage')
    return kind, Machine.objects.create(makerspace=space, machine_type=kind, name='d13-usage')


def seed(space, key):
    """One retained row per metric `key` controls."""
    now = timezone.now()
    if key == 'member_accounts':
        from tests.accounts.account_factories import make_membership
        make_membership(person('d13-usage-member'), space)
    elif key == 'request_workflow':
        from apps.hardware_requests.models import HardwareRequest
        from tests.return_helpers import make_issued_request, make_product
        issued = make_issued_request(space, actor(), [(make_product(space), 1)])
        HardwareRequest.objects.filter(pk=issued.pk).update(issued_at=now)
    elif key == 'bookings':
        from tests.accounts.deletion_factories import booking
        booking(person('d13-usage-booker'), space)
    elif key == 'machines':
        from apps.bookings.models import BookableSpace, Booking
        from apps.machines.models import MachineUsageEntry
        kind, row = machine(space)
        resource = BookableSpace.objects.create(makerspace=space, name='Lathe bay', machine_type=kind)
        Booking.objects.create(space=resource, name='Member', email='m@example.com', phone='123456789',
                               starts_at=now - timedelta(hours=2), ends_at=now - timedelta(hours=1), status='confirmed')
        MachineUsageEntry.objects.create(machine=row, hours='2', started_at=now)
    elif key == 'machine_service':
        from apps.machines.models import MachineServiceRequest, ServiceBucket
        _, row = machine(space)
        MachineServiceRequest.objects.create(
            makerspace=space, bucket=ServiceBucket.objects.create(machine=row, name='Main'), assigned_machine=row,
            requester=person('d13-usage-requester'), title='Job', status='completed', completed_at=now,
            actual_minutes=180)
    elif key == 'events':
        from tests.accounts.deletion_factories import registration
        registration(person('d13-usage-attendee'), space)
    elif key == 'devices':
        from apps.devices.models import Device
        Device.objects.create(makerspace=space, kind=Device.Kind.GENERIC, name='d13-usage')
    elif key == 'mobile':
        seed_mobile(space)
    elif key == 'machine':
        machine(space)
    elif key == 'asset':
        from apps.inventory.models import InventoryAsset
        from tests.return_helpers import make_product
        InventoryAsset.objects.create(makerspace=space, product=make_product(space), asset_tag='d13-usage',
                                      status='available')


def seed_mobile(space):
    from apps.accounts.models_activity import DeviceActivityDay
    from apps.accounts.models_devices import NativeAppRegistration
    from tests.accounts.account_factories import device_grant
    NativeAppRegistration.objects.create(makerspace=space, app_id='d13.usage.space', platform='ios',
                                         environment='production', verifier_config_key='private', status='approved')
    registration, _ = NativeAppRegistration.objects.get_or_create(
        makerspace=None, app_id='test.app', platform='android', environment='production',
        defaults={'verifier_config_key': 'private', 'status': 'approved'})
    grant = device_grant(person('d13-usage-grantee'), registration, attestation_subject_fingerprint='a' * 64)
    DeviceActivityDay.objects.create(grant=grant, makerspace=space, local_day=timezone.localdate(), platform='android')
