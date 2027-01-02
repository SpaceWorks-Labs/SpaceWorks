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
from tests.makerspaces.purge_order_recorder import record_purge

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


def test_the_purge_of_a_whole_space_keeps_the_lock_order(space, root):
    Makerspace.objects.filter(pk=space.pk).update(archived_at=timezone.now())
    space.refresh_from_db()
    with record_purge(present=(ReimbursementProgramme,)) as recorder:
        lifecycle.purge(space, root)
    assert not (faults := recorder.faults()), "\n".join(faults)
