"""Device/bridge/watch/shelf/snapshot HTTP admissions share their tenant budget."""
from concurrent.futures import wait
from threading import Barrier

import pytest
from tests.support.concurrency import _BoundedThreadPoolExecutor as ThreadPoolExecutor
from django.core.cache import cache
from django.db import close_old_connections, connection, connections
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.devices.models import AdapterCommand, AdapterWatch, Device, DeviceEnrollment, DeviceEvent, ShelfCheck
from apps.managed_hosting.extra_quotas import extra_used
from tests.devices.route_world_cx11b_g3 import watch, world
from tests.modules.switch_matrix_object_helpers import client_for, response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_devices]


def state():
    return [list(model.objects.order_by("pk").values()) for model in
        (Device, DeviceEnrollment, DeviceEvent, AdapterWatch, AdapterCommand, ShelfCheck, AuditLog)]


def request(w, op, index=0):
    if op in {"adapter", "printer", "label_printer"}:
        return w.client, "admin-device-list", [w.space.pk], {"kind": op, "name": "Capacity " + str(index)}
    if op in {"staff_watch", "owner_watch"}:
        if op == "owner_watch":
            return w.owner, "member-adapter-watch-start", [w.job.pk], {}
        return w.client, "admin-adapter-watch-create", [w.binding.pk], {"reason": "Inspect", "record": False}
    if op == "shelf":
        from tests.return_helpers import make_product
        product = make_product(w.space, storage_location="Shelf " + str(index))
        return w.client, "admin-shelf-checks", [w.space.pk], {"scope_label": "Shelf walk", "entries": [
            {"location": product.storage_location, "status": "ok", "note": "Checked"}]}
    saved = watch(w)
    if op == "watch_snapshot":
        return w.client, "admin-adapter-watch-snapshot", [saved.pk], {}
    return w.client, "admin-adapter-binding-command", [w.binding.pk], {
        "capability": "media.snapshot", "command": "snapshot", "params": {"watch_id": str(saved.pk)}}


def send(prepared):
    caller, name, args, body = prepared
    return caller.post(reverse("devices:" + name, args=args), body, format="json")


def allowance(w, key, value):
    w.space.resource_limit_overrides = {key: value}
    w.space.save(update_fields=["resource_limit_overrides"])
    cache.clear()


OPS = [("devices", "printer"), ("devices", "label_printer"), ("devices", "adapter"),
       ("adapter_bridges", "adapter"), ("adapter_watch_streams", "staff_watch"),
       ("adapter_watch_streams", "owner_watch"), ("shelf_checks_monthly", "shelf")]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("key,op", OPS)
def test_each_capacity_writer_refuses_zero_then_admits_exact_last_slot(native, key, op, settings):
    settings.MANAGED_PLANS_ENABLED = False
    w = world(native)
    prepared = request(w, op)
    used = extra_used(w.space, key)
    allowance(w, key, 0)
    before = state()
    with no_domain_writes():
        refused = send(prepared)
    assert response_pair(refused) == (409, key + "_quota_reached")
    assert state() == before
    allowance(w, key, used + 1)
    admitted = send(prepared)
    assert response_pair(admitted) == (201, None), admitted.data
    assert extra_used(w.space, key) == used + 1
    # Repeating the same viewer's live watch reuses its slot. Use a different
    # viewer to exercise admission of a new watch at capacity.
    overflow = prepared
    if key == "adapter_watch_streams":
        other_viewer = "owner_watch" if op == "staff_watch" else "staff_watch"
        overflow = request(w, other_viewer)
    before = state()
    with no_domain_writes():
        refused = send(overflow)
    assert response_pair(refused) == (409, key + "_quota_reached")
    assert state() == before
    action = "devices.created" if key in {"devices", "adapter_bridges"} else (
        "devices.adapter_watch_started" if key == "adapter_watch_streams" else "devices.shelf_check_saved")
    # The adapter fixture already creates a device, but never a watch or a shelf walk.
    assert AuditLog.objects.filter(makerspace=w.space, action=action).count() == (
        2 if key in {"devices", "adapter_bridges"} else 1)


PAIRS = [("devices", "label_printer", "adapter"), ("adapter_bridges", "adapter", "adapter"),
         ("adapter_watch_streams", "staff_watch", "owner_watch"),
         ("adapter_snapshots", "watch_snapshot", "generic_snapshot"), ("shelf_checks_monthly", "shelf", "shelf")]


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("key,left,right", PAIRS)
def test_mixed_http_creators_contend_for_one_capacity_slot(native, key, left, right, settings):
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    settings.MANAGED_PLANS_ENABLED = False
    w = world(native)
    calls = [request(w, left, 0), request(w, right, 1)]
    # APIClient holds mutable request/session state; each worker needs its own.
    if calls[0][0] is calls[1][0]:
        calls[1] = (client_for(w.actor, w.space, native), *calls[1][1:])
    used = extra_used(w.space, key)
    allowance(w, key, used + 1)
    audits = set(AuditLog.objects.values_list("pk", flat=True))
    barrier = Barrier(2)

    def worker(prepared):
        close_old_connections()
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '5s'")
            barrier.wait(timeout=10)
            response = send(prepared)
            return response_pair(response)
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker, prepared) for prepared in calls]
        _, pending = wait(futures, timeout=25)
        assert pending == set()
        results = [future.result(timeout=1) for future in futures]
    assert sorted(results) == [(201, None), (409, key + "_quota_reached")]
    assert extra_used(w.space, key) == used + 1
    action = {"devices": "devices.created", "adapter_bridges": "devices.created",
        "adapter_watch_streams": "devices.adapter_watch_started", "adapter_snapshots": "devices.adapter_command_queued",
        "shelf_checks_monthly": "devices.shelf_check_saved"}[key]
    assert AuditLog.objects.exclude(pk__in=audits).filter(makerspace=w.space, action=action).count() == 1
