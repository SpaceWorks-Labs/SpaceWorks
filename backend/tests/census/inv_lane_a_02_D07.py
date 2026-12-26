"""D07 inventory lane A, part 2: the declared cases of `test_inv_lane_a_01_D07` and the guard exports they back.

`CASES` is the single source: the test parametrizes over it, and `RUNTIME_RELATIONS`, `SOURCE_INPUT_HTTP_CASES` and
`SOURCE_INPUT_EXEMPTIONS` are DERIVED from it, so an item is credited only while its executed case exists. Importing this
module never touches the database (every value resolver is lazy).
"""
import pytest

TEST = "tests/census/test_inv_lane_a_01_D07.py::test_request_input_has_real_foreign_and_missing_probes"
EXPECT = {"retired": (410, "certifications_retired")}

# relation: (qualified serializer, field path) or None; scalar: [(file, line, key)] read by the case's route
CASES = [
    {"id": "api-key-request-makerspace", "op": "admin-api-key-requests", "method": "POST", "field": "makerspace",
     "where": "body", "expect": "tenant", "pair": "space",
     "relation": ("apps.admin_api.api_client_serializers_clients.ApiKeyRequestSerializer", "makerspace"), "scalar": []},
    {"id": "plan-renewal-smart-group", "op": "admin-membership-plans", "method": "POST", "field": "renewal_smart_group",
     "where": "body", "expect": "conceal", "pair": "smartgroup",
     "relation": ("apps.admin_api.serializers_membership_plans.MembershipPlanSerializer", "renewal_smart_group"), "scalar": []},
    {"id": "certification-type-machine-type", "op": "admin-certification-types", "method": "POST", "field": "machine_type",
     "where": "body", "expect": "retired", "pair": "row:machines.MachineType",
     "relation": ("apps.admin_api.serializers_certifications.CertificationTypeSerializer", "machine_type"), "scalar": []},
    {"id": "volunteer-hours-member-id", "op": "admin-volunteer-hours", "method": "GET", "field": "member_id", "where": "query",
     "expect": "filter", "pair": "volunteer", "relation": None,
     "scalar": [("apps/admin_api/views_community_volunteer.py", 50, "member_id"),
                ("apps/admin_api/views_community_volunteer.py", 51, "member_id")]},
    {"id": "volunteer-credits-member-id", "op": "admin-volunteer-credits", "method": "GET", "field": "member_id",
     "where": "query", "expect": "filter", "pair": "volunteer", "relation": None,
     "scalar": [("apps/admin_api/views_community_volunteer.py", 113, "member_id"),
                ("apps/admin_api/views_community_volunteer.py", 114, "member_id")]},
    {"id": "guest-passes-id", "op": "admin-guest-passes", "method": "GET", "field": "id", "where": "query",
     "expect": "filter", "pair": "row:makerspaces.GuestPass", "relation": None,
     "scalar": [("apps/admin_api/views_guest_passes.py", 88, "id")]},
    {"id": "job-board-machine-type-id", "op": "admin-machine-job-board", "method": "GET", "field": "machine_type_id",
     "where": "query", "expect": "conceal", "pair": "row:machines.MachineType", "relation": None,
     "scalar": [("apps/admin_api/views_machine_job_board.py", 78, "machine_type_id")]},
    {"id": "membership-roster-makerspace-id", "op": "admin-memberships-roster", "method": "GET", "field": "makerspace_id",
     "where": "query", "expect": "tenant", "pair": "space", "relation": None,
     "scalar": [("apps/admin_api/views_member_memberships.py", 110, "makerspace_id")]},
    {"id": "membership-requests-makerspace-id", "op": "admin-membership-requests", "method": "GET", "field": "makerspace_id",
     "where": "query", "expect": "tenant", "pair": "space", "relation": None,
     "scalar": [("apps/admin_api/views_member_memberships.py", 152, "makerspace_id")]},
    {"id": "loan-context-intended-booking-id", "op": "admin-request-booking-context", "method": "GET", "field": "intended_booking_id",
     "where": "query", "expect": "conceal", "pair": "row:bookings.Booking", "relation": None,
     "scalar": [("apps/bookings/views_loan_context.py", 24, "intended_booking_id")]},
    {"id": "accessible-spaces-makerspace-id", "op": "admin-accessible-booking-spaces", "method": "GET", "field": "makerspace_id",
     "where": "query", "expect": "tenant", "pair": "space", "relation": None,
     "scalar": [("apps/bookings/views_accessible_spaces.py", 29, "makerspace_id")]},
]

# Reviewed N/A: the read is not client input.
SOURCE_INPUT_EXEMPTIONS = {
    ("apps/admin_api/views_machine_operators.py", 90, "user_id"):
        "payload['user_id'] is ASSIGNED from the path kwarg user_pk (the slot `admin-machine-operator` probes), never read from client data",
}

# (case id, transport) -> strict-xfail reason: a product defect confirmed by an executed run (CENSUS-D07-2 family)
DEFECTS = {}  # the smart-group 400 was fixed in the product (run d07inva-42: the strict xfail XPASSed), so its xfail is removed


def defect_marks(case, transport, exception):
    reason = DEFECTS.get((case["id"], transport))
    return [] if reason is None else [pytest.mark.xfail(strict=True, raises=exception, reason=reason)]


def local_foreign(case):
    """fn(home, away) -> (local value, foreign value) of the case's input, resolved when the case runs."""
    kind = case["pair"]

    def pair(home, away):
        if kind == "space":
            return home.space.pk, away.space.pk
        if kind == "actor":
            return home.actor.pk, away.actor.pk
        if kind == "volunteer":  # staff never log their own hours (2187), so the witness rows are a second member's
            from tests.census.inv_lane_a_01_D07 import _other_member
            return _other_member(home).pk, _other_member(away).pk
        if kind == "smartgroup":
            from apps.groupings.models import SmartGroup
            return tuple(SmartGroup.objects.create(makerspace=world.space, name="D07 lane A group").pk for world in (home, away))
        from tests.census.adapters.d07_models import local_row
        from django.apps import apps
        model = apps.get_model(kind.split(":", 1)[1])
        return local_row(model, home).pk, local_row(model, away).pk
    return pair


RUNTIME_RELATIONS = {case["relation"] for case in CASES if case["relation"]} | {
    ("apps.admin_api.serializers_inventory_products.InventoryProductAdminSerializer", "box"),
    ("apps.admin_api.serializers_inventory_products.InventoryProductAdminSerializer", "category"),
}
SOURCE_INPUT_HTTP_CASES = {item: TEST + "[" + case["id"] + "]" for case in CASES for item in case["scalar"]}
