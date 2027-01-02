"""Each purge locks its tables in the order of ``apps.core.lock_order``, also for rows no test creates."""
import pytest
from django.utils import timezone

from apps.accounts.models import User
from apps.event_reimbursements.models import ReimbursementProgramme
from apps.makerspaces import lifecycle, module_purge
from apps.makerspaces.capability_purge import purge_capability
from apps.makerspaces.capability_purge_plans import PLANS as CAPABILITIES
from apps.makerspaces.models import Makerspace
from apps.makerspaces.module_purge import purge_module
from apps.makerspaces.module_purge_plans import PLANS as MODULES
from apps.makerspaces.module_registry import core_module_keys
from tests.makerspaces.purge_order_recorder import LEVELS, record_purge

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def space():
    space = Makerspace.objects.create(name="Purge order", slug="purge-order")
    Makerspace.objects.filter(pk=space.pk).update(enabled_modules=sorted(core_module_keys()), enabled_features=[])
    space.refresh_from_db()
    return space


@pytest.fixture
def root():
    return User.objects.create_superuser(username="purge-order", email="purge-order@example.test", password="x")


@pytest.mark.parametrize("key", [plan.key for plan in MODULES])
def test_a_module_purge_keeps_the_lock_order(space, root, key):
    with record_purge(present=(ReimbursementProgramme,)) as recorder:
        purge_module(space, key, root)
    assert not (faults := recorder.faults()), "\n".join(faults)


@pytest.mark.parametrize("key", [plan.key for plan in CAPABILITIES])
def test_a_capability_purge_keeps_the_lock_order(space, root, key):
    with record_purge() as recorder:
        purge_capability(space, key, root)
    assert not (faults := recorder.faults()), "\n".join(faults)


def test_a_purge_without_its_early_locks_is_noticed(space, root, monkeypatch):
    monkeypatch.setattr(module_purge, "lock_purge_children", lambda *_args: None)
    with record_purge() as recorder:
        purge_module(space, "machine_service", root)
    assert [fault.split(" (")[0] for fault in recorder.faults()] == [
        "machines_machineservicerequest", "machines_servicequeue"]


def test_a_lock_of_too_few_channels_is_noticed(space, root, monkeypatch):
    from apps.integrations import notification_privacy
    lock = notification_privacy.lock_channel_purge_settings
    monkeypatch.setattr(notification_privacy, "lock_channel_purge_settings", lambda space, *_all: lock(space, "sms", "whatsapp"))
    _archive(space)
    with record_purge(present=(ReimbursementProgramme,)) as recorder:
        lifecycle.purge(space, root)
    assert [fault.split(" was ")[0] for fault in recorder.faults()] == ["integrations_channelconfiguration"]


def _archive(space):
    Makerspace.objects.filter(pk=space.pk).update(archived_at=timezone.now())
    space.refresh_from_db()


def test_the_purge_of_a_whole_space_keeps_the_lock_order(space, root):
    _archive(space)
    with record_purge(present=(ReimbursementProgramme,)) as recorder:
        lifecycle.purge(space, root)
    assert not (faults := recorder.faults()), "\n".join(faults)


def test_the_purge_of_an_aborted_import_keeps_the_lock_order(space, root, monkeypatch):
    monkeypatch.setattr("apps.tenant_migration.aborted_import_purge.require_signed_abort", lambda _space: None)
    Makerspace.objects.filter(pk=space.pk).update(lifecycle_state=Makerspace.LifecycleState.ABORTED)
    space.refresh_from_db()
    with record_purge(present=(ReimbursementProgramme,)) as recorder:
        lifecycle.purge(space, root)
    assert not (faults := recorder.faults()), "\n".join(faults)
    # The accounts the import created are locked with the acting one, before the first row of a later level.
    tables = [(source, table) for _outer, trace in recorder.transactions for table, source, *_ in trace]
    later = next(n for n, (_source, table) in enumerate(tables) if LEVELS[table] > LEVELS["accounts_user"])
    assert "lock accounts.User" in dict(tables[:later])
    assert "lock accounts.User" not in dict(tables[later:])
