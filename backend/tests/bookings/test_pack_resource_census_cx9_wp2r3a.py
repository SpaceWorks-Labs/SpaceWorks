"""The configuration import is a resource creator too; quota rollback is atomic."""
from copy import copy, deepcopy

import pytest
from django.db import connection

from apps.audit.models import AuditLog
from apps.bookings.models import BookableSpace
from apps.makerspaces.space_pack_export import export_pack
from apps.makerspaces.space_pack_format import seal
from apps.managed_hosting.extra_quota_counters import COUNTERS
from tests.bookings.census_support_cx9_wp2r3a import routes_reaching
from tests.bookings.route_support_cx11b_g1 import Route, world
from tests.bookings.test_resource_census_cx9_wp2r3a import (
    ACTIONS, PACK, operations, quota, request, snapshot,
)
from tests.limits_0120.creator_races_cx7 import race_creators
from tests.modules.switch_matrix_helpers import fill
from tests.modules.switch_matrix_object_helpers import client_for, response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_bookings]


def prepare_pack(w, operation, suffix=""):
    template, method = operation
    url = fill(template, w.tenant)
    w.tenant.refresh_from_db()
    config = deepcopy(export_pack(w.actor, w.tenant)["configuration"])
    # Use the exported schema instead of duplicating the booking-rules fields.
    rule = deepcopy(config["booking_rules"][0])
    rule["name"] = "Imported studio " + suffix
    config["booking_rules"].append(rule)
    payload = seal(config)
    preview = getattr(w.client, method.lower())(url, {"pack": payload}, format="json")
    assert response_pair(preview) == (200, None), preview.data
    return {"pack": payload, "dry_run": False, "base_checksum": preview.data["base_checksum"]}


def pack_request(w, operation, suffix="", prepared=None):
    template, method = operation
    payload = prepared if prepared is not None else prepare_pack(w, operation, suffix)
    return getattr(w.client, method.lower())(fill(template, w.tenant), payload, format="json")


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_every_discovered_pack_creator_zero_last_next_is_atomic(native, settings):
    settings.MANAGED_PLANS_ENABLED = False
    w = world(Route("pack-resource-census"), native)
    discovered = routes_reaching(PACK)
    assert discovered, "Pack creator disappeared; reconcile its quota contract"
    for index, operation in enumerate(discovered):
        used = COUNTERS["bookable_spaces"](w.tenant)
        quota(w, 0)
        before = snapshot()
        refused = pack_request(w, operation, str(index))
        assert response_pair(refused) == (409, "bookable_spaces_quota_reached")
        assert snapshot() == before
        quota(w, used + 1)
        audit_ids = set(AuditLog.objects.values_list("pk", flat=True))
        admitted = pack_request(w, operation, str(index))
        assert response_pair(admitted) == (200, None), admitted.data
        assert admitted.data["applied"] is True
        row = BookableSpace.objects.get(makerspace=w.tenant, name="Imported studio " + str(index))
        assert (row.is_active, row.is_public, row.machine_id, row.machine_type_id) == (True, False, None, None)
        assert COUNTERS["bookable_spaces"](w.tenant) == used + 1
        actions = list(AuditLog.objects.exclude(pk__in=audit_ids).order_by("pk").values_list("action", flat=True))
        assert actions == ["makerspace.updated",
            "booking.space_created", "booking.space_rules_updated", "makerspace.space_pack_applied"]
        before = snapshot()
        refused = pack_request(w, operation, "excess " + str(index))
        assert response_pair(refused) == (409, "bookable_spaces_quota_reached")
        assert snapshot() == before


@pytest.mark.django_db(transaction=True)
def test_pack_and_each_other_resource_creator_share_the_same_last_slot(settings):
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    from rest_framework.exceptions import APIException
    settings.MANAGED_PLANS_ENABLED = False
    w = world(Route("pack-resource-race"), False)
    w.links = {}
    clients = [w.client, client_for(w.actor, w.tenant, False)]
    for packed in routes_reaching(PACK):
        # Also include pack versus pack; no privileged import bypass is exempt.
        for other in [*operations(), (PACK, packed)]:
            quota(w, COUNTERS["bookable_spaces"](w.tenant) + 1)
            previous = COUNTERS["bookable_spaces"](w.tenant)
            audit_ids = set(AuditLog.objects.values_list("pk", flat=True))
            prepared = [prepare_pack(w, packed, str(previous) + str(index)) if index == 0 or other[0] == PACK
                else None for index in range(2)]
            outcomes = {}

            def create(index):
                own = copy(w)
                own.tenant = type(w.tenant).objects.get(pk=w.tenant.pk)
                own.client = clients[index]
                op = (PACK, packed) if index == 0 else other
                response = pack_request(own, op[1], prepared=prepared[index]) if op[0] == PACK else request(own, op, str(previous))
                pair = response_pair(response)
                outcomes[index] = pair
                if pair[0] == 409:
                    # Both previews predate the race. A losing import's checksum
                    # therefore refuses before quota admission, by contract.
                    assert pair == (409, "stale_pack_preview" if op[0] == PACK else "bookable_spaces_quota_reached"), response.data
                    error = APIException({"code": pair[1]})
                    error.status_code = 409
                    raise error
                assert pair == (200 if op[0] == PACK else 201, None), response.data

            results = race_creators(create)
            winner = next(index for index, pair in outcomes.items() if pair[0] < 400)
            loser_kind = other[0] if winner == 0 else PACK
            assert results == [(201, "created"), (409,
                "stale_pack_preview" if loser_kind == PACK else "bookable_spaces_quota_reached")]
            assert COUNTERS["bookable_spaces"](w.tenant) == previous + 1
            winner_kind = PACK if winner == 0 else other[0]
            actions = list(AuditLog.objects.exclude(pk__in=audit_ids).order_by("pk").values_list("action", flat=True))
            assert actions == (["makerspace.updated", "booking.space_created", "booking.space_rules_updated",
                "makerspace.space_pack_applied"] if winner_kind == PACK else [ACTIONS[winner_kind]])
