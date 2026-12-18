"""Live resource creators: zero/last/next, retained rows and shared quota races."""
from itertools import combinations_with_replacement

import pytest
from django.core.cache import cache
from django.db import connection

from apps.audit.models import AuditLog
from apps.bookings.admin import BookableSpaceAdmin
from apps.bookings.models import BookableSpace
from apps.bookings.serializers_space_write import BookableSpaceWriteSerializer
from apps.machines.models import Machine, MachineType
from apps.makerspaces.limit_registry import ENFORCEMENT
from apps.managed_hosting.extra_quota_counters import COUNTERS
from tests.bookings.census_support_cx9_wp2r3a import routes_reaching, writers_of
from tests.bookings.route_support_cx11b_g1 import Route, world
from tests.limits_0120.creator_races_cx7 import race_creators
from tests.modules.switch_matrix_helpers import fill
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_bookings]
CREATE = "apps.bookings.services_spaces.create_space"
CLONE = "apps.bookings.services_clone.clone_space"
PACK = "apps.makerspaces.space_pack_services.apply_pack"
# These are builders for the discovered writer roots, not an operation list.
ACTIONS = {CREATE: "booking.space_created", CLONE: "booking.space_cloned"}


def operations():
    packed = set(routes_reaching(PACK))
    return [(target, route) for target in ACTIONS for route in routes_reaching(target) if route not in packed]


def quota(w, value):
    w.tenant.resource_limit_overrides = {"bookable_spaces": value}
    w.tenant.save(update_fields=["resource_limit_overrides"])
    cache.clear()


def snapshot():
    return [list(model.objects.order_by("pk").values()) for model in (BookableSpace, AuditLog)]


def request(w, operation, suffix=""):
    target, (template, method) = operation
    url = fill(template, w.tenant).replace("987654", str(w.room.pk))
    body = {"name": "Studio \u03bb\u6f22" + suffix, "kind": "other"} if target == CREATE else {"copy_booking_rules": True}
    if target == CREATE:
        body.update(w.links)
    return getattr(w.client, method.lower())(url, body, format="json")


def test_every_resource_writer_and_live_creator_has_a_case():
    # Development-only showcase and e2e seeding do not admit tenant HTTP writes.
    assert writers_of("BookableSpace") == set(ACTIONS) | {
        "apps.operations.management.commands._seed_e2e_discovery.seed_discovery"}
    assert ENFORCEMENT["bookable_spaces"] == ("bookings/services_spaces.py", "bookable_spaces")
    found = operations()
    assert {target for target, _route in found} == set(ACTIONS)
    assert len(found) == len(set(found))
    assert all(method == "POST" for _target, (_template, method) in found)
    # Pack imports are an additional real creator, tested in the pack census.
    assert set(routes_reaching(CREATE)) - {route for _target, route in found} == set(routes_reaching(PACK))


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("link", ["none", "type", "machine"])
def test_every_discovered_resource_creator_zero_last_next(native, link, settings):
    settings.MANAGED_PLANS_ENABLED = False
    w = world(Route("resource-census"), native)
    w.links = {}
    if link != "none":
        kind = MachineType.objects.create(makerspace=w.tenant, name="Census laser", slug="census-laser")
        w.room.machine_type = kind
        w.links["machine_type"] = kind.pk
        if link == "machine":
            machine = Machine.objects.create(makerspace=w.tenant, machine_type=kind, name="Census machine")
            w.room.machine = machine
            w.links["machine"] = machine.pk
        w.room.save(update_fields=["machine_type", "machine"])
    from tests.modules.test_switch_matrix_objects_rest_isolation import rolled_back
    for operation in operations():
        with rolled_back():
            if operation[0] == CREATE and link == "machine":
                # The writer creates a second resource; free the one-resource-per-
                # machine link on the seed before testing that independent quota.
                BookableSpace.objects.filter(pk=w.room.pk).update(machine=None)
            quota(w, 0)
            before = snapshot()
            with no_domain_writes():
                refused = request(w, operation)
            assert response_pair(refused) == (409, "bookable_spaces_quota_reached")
            assert snapshot() == before
            quota(w, 2)
            audit_ids = set(AuditLog.objects.values_list("pk", flat=True))
            admitted = request(w, operation)
            assert response_pair(admitted) == (201, None), admitted.data
            row = BookableSpace.objects.get(pk=admitted.data["id"])
            assert (row.makerspace_id, row.is_active, row.machine_type_id) == (
                w.tenant.pk, True, w.links.get("machine_type"))
            assert row.machine_id == (w.links.get("machine") if operation[0] == CREATE else None)
            assert COUNTERS["bookable_spaces"](w.tenant) == 2
            assert list(AuditLog.objects.exclude(pk__in=audit_ids).values_list("action", flat=True)) == [ACTIONS[operation[0]]]
            before = snapshot()
            with no_domain_writes():
                refused = request(w, operation, " next")
            assert response_pair(refused) == (409, "bookable_spaces_quota_reached")
            assert snapshot() == before


def test_control_is_read_only_and_resource_activation_is_server_owned():
    from django.contrib import admin
    from types import SimpleNamespace
    from apps.accounts.models import User
    model_admin = BookableSpaceAdmin(BookableSpace, admin.site)
    request = SimpleNamespace(user=User(is_superuser=True, is_active=True))
    assert model_admin.has_add_permission(request) is False
    assert model_admin.has_change_permission(request) is False
    assert model_admin.has_delete_permission(request) is False
    assert set(model_admin.readonly_fields) == {field.name for field in BookableSpace._meta.fields}
    payload = BookableSpaceWriteSerializer(data={"name": "Retained", "is_active": True}, partial=True)
    assert payload.is_valid(), payload.errors
    assert payload.validated_data == {"name": "Retained"}


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_every_pair_of_discovered_resource_creators_shares_the_last_slot(native, settings):
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    settings.MANAGED_PLANS_ENABLED = False
    w = world(Route("resource-race"), native)
    w.links = {}
    from rest_framework.exceptions import APIException
    from tests.modules.switch_matrix_object_helpers import client_for
    callers = [w.client, client_for(w.actor, w.tenant, native)]
    for pair in combinations_with_replacement(operations(), 2):
        # Each pair receives one fresh slot without deleting immutable audit history.
        before = COUNTERS["bookable_spaces"](w.tenant)
        quota(w, before + 1)
        audit_ids = set(AuditLog.objects.values_list("pk", flat=True))
        winners = []

        def create(index):
            from copy import copy
            own = copy(w)
            own.client = callers[index]
            response = request(own, pair[index], str(index))
            if response_pair(response) == (409, "bookable_spaces_quota_reached"):
                error = APIException({"code": "bookable_spaces_quota_reached"})
                error.status_code = 409
                raise error
            assert response_pair(response) == (201, None), response.data
            winners.append(pair[index][0])

        assert race_creators(create) == [(201, "created"), (409, "bookable_spaces_quota_reached")]
        assert COUNTERS["bookable_spaces"](w.tenant) == before + 1
        actions = list(AuditLog.objects.exclude(pk__in=audit_ids).values_list("action", flat=True))
        assert len(winners) == 1
        assert actions == [ACTIONS[winners[0]]]
