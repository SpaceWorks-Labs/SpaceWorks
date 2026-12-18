"""Exact verdicts for the compatibility staff lists and retired grants."""
from functools import partial

from tests.census.inventory_census_D07 import answer
from tests.census.inv_lane_a_01_D07 import STAFF_LISTS


LISTS = {**STAFF_LISTS, "admin-users-space-managers": "space_manager"}
REFUSAL = (403, "permission_denied")
EMPTY_PAGE = {"count": 0, "next": None, "previous": None, "results": []}


def _retired_writer_body(body, _schema, _world, _options, _values, _op):
    # 1273 lane 5: the retired writer decodes StaffCreateSerializer (@extend_schema request), not the list's StaffMembershipSerializer
    from apps.admin_api.serializers_users import StaffCreateSerializer

    serializer = StaffCreateSerializer(data=body)
    serializer.is_valid(raise_exception=True)
    return body, serializer


def handles(op):
    return op.bare_name in LISTS and op.method in {"GET", "POST"}


def assert_legacy_staff(op, world, clients, transport, refused_request):
    from apps.makerspaces.models import MakerspaceMembership
    from tests.census.adapters.d07_authority import policy_for, recorded_authority, verify_policy
    from tests.census.adapters.d07_factory import from_objects, prepare
    from tests.census.assertions_census_D07 import require_success
    from tests.stage4.helpers import bearer_client

    manager = world.actors["space_manager"]
    local = from_objects(world.home, manager, world.base.rows[world.home.pk], world.base.clients)
    target_role = LISTS[op.bare_name]
    body = {"username": "d07-legacy-staff", "makerspace_id": world.home.pk, "role": target_role}
    prepared = prepare(op, local, transport=transport, values=body if op.method == "POST" else None,
                       constructor=partial(_retired_writer_body, body) if op.method == "POST" else None)
    if transport == "native":
        # 1290 sweep: the compatibility URLs have no native tenant target; backend/apps/makerspaces/origin_scope.py:117-142 and origin_scope_routes.py:102-112
        for slug, client in clients.items():
            response = refused_request(client, prepared)
            assert answer(response) == REFUSAL, (op.key, slug, response.data)
        return
    if op.method == "POST":
        # 1290 sweep: submit a valid legacy grant command and prove the writer is retired, behind its original action check; backend/apps/admin_api/views_users.py:66-81
        with recorded_authority(manager, world.home.pk) as log:
            response = refused_request(clients["space_manager"], prepared)
        verify_policy(policy_for(op), log)
        assert answer(response) == (400, "invalid"), (op.key, response.data)
        assert response.data["detail"] == "Grant staff roles through the staff-roles API."
        for slug, client in clients.items():
            if slug != "space_manager":
                response = refused_request(client, prepared)
                assert answer(response) == REFUSAL, (op.key, slug, response.data)
        return

    # 1290 sweep: prove that the target's real staff row exists and exercise manager-list concealment; backend/apps/admin_api/views_users.py:45-64
    target = MakerspaceMembership.staff_tracks.get(makerspace=world.home, user=world.actors[target_role])
    for slug, client in clients.items():
        if slug != "space_manager":
            response = refused_request(client, prepared)
            assert answer(response) == REFUSAL, (op.key, slug, response.data)
            continue
        with recorded_authority(manager, world.home.pk) as log:
            response = refused_request(client, prepared)
        verify_policy(policy_for(op), log)
        if target_role == "space_manager":
            assert answer(response) == (200, None) and response.data == EMPTY_PAGE
        else:
            require_success(op, response)
            assert target.pk in {row["id"] for row in response.data["results"]}
    if target_role == "space_manager":
        from tests.fixed_roles.helpers import _fixture_platform

        platform = bearer_client(_fixture_platform())
        response = require_success(op, refused_request(platform, prepared))
        assert target.pk in {row["id"] for row in response.data["results"]}
