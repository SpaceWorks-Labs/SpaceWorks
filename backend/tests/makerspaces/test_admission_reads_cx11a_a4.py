"""A4 public admission and owner history, including ledger-only refund estimates."""
import pytest

from apps.makerspaces.membership_invite_links import create_link
from apps.makerspaces.membership_plan_policy import render_public_plans
from apps.makerspaces.membership_plan_services import create_term
from tests.events.route_support_cx11a_a4 import exact, send
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_gap_helpers_cx11a import http_cycle
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot, world
from tests.payments.refund_case_helpers import charge

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("route,feature", [("public-membership-plans", "public_plans"),
                                        ("public-membership-invite", "admission_tools")])
def test_public_admission_returns_retained_plan_or_unused_invite(native, route, feature):
    space, client, foreign, rows = world(native)
    plan = rows["plan"]
    type(plan).objects.filter(pk=plan.pk).update(is_public=True)
    link, code = create_link(rows["role"].member, space, label="A4 public invite", plan_id=plan.pk)
    kwargs = {"makerspace_slug": space.slug}
    if feature == "admission_tools":
        kwargs["code"] = code
    def inspect(response):
        data = response.data
        if feature == "public_plans":
            assert [(r["id"], r["slug"]) for r in data] == [(plan.pk, plan.slug)]
        else:
            assert data == {"valid": True, "plan_id": plan.pk, "plan_name": plan.name, "label": "A4 public invite",
                            "plan": render_public_plans(space, [plan])[0]}
            assert (data["plan"]["amount"], data["plan"]["currency"]) == ("0.00", "usd")
            link.refresh_from_db()
            assert link.uses == 0
    def observe(enabled, switched):
        # 486/494: these are public reads; no tenant standing is required.
        response = send(foreign, route, kwargs, method="get")
        exact(response, 200 if enabled else 404,
              None if enabled else "feature_disabled" if "." in switched else "module_disabled")
        if enabled:
            inspect(response)
    http_cycle(space, client, "membership." + feature, route, kwargs, inspect=inspect, observe=observe,
        extra_switches=(("membership", (404, "module_disabled")),),
        missing_kwargs={**kwargs, "makerspace_slug": "a4-missing"}, missing_pair=(404, "not_found"))


@pytest.mark.parametrize("native", [False, True])
def test_own_history_retains_term_event_and_hides_staff_reason(native):
    space, _, foreign, rows = world(native)
    term = create_term(rows["role"].member, rows["membership"], rows["plan"])
    client = member_client(rows["membership"].user, native)
    kwargs = {"makerspace_id": space.pk}
    def inspect(response):
        data = response.data
        assert len(data) == 1
        assert (data[0]["kind"], data[0]["plan"], data[0]["reason"], data[0]["lifetime"]) == (
            "active", rows["plan"].name, "", False)
        assert term.status_events.count() == 1
    http_cycle(space, client, "membership.history", "member-membership-history", kwargs, inspect=inspect,
        extra_switches=(("membership", (404, "module_disabled")),), foreign=foreign,
        foreign_pair=(403, "permission_denied") if native else (404, "not_found"),
        missing_kwargs={"makerspace_id": 2147483647}, missing_pair=(404, "not_found"))


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["membership", "payments", "charges.enabled", "membership.history"])
def test_refund_suggestion_is_core_owner_ledger_read_even_with_optional_switch_off(native, key):
    space, _, _, rows = world(native)
    user, membership = rows["membership"].user, rows["membership"]
    payment = charge(space, user, subject_type="makerspace_membership", subject_id=membership.pk, status="pending")
    client = member_client(user, native)
    from tests.events.checkin_helpers import make_member
    peer = member_client(make_member(space, username="a4-refund-peer"), native)
    kwargs = {"makerspace_id": space.pk, "payment_id": payment.pk}
    def check():
        with no_domain_writes():
            data = exact(send(client, "member-refund-suggestion", kwargs, method="get"))
            exact(send(peer, "member-refund-suggestion", kwargs, method="get"), 404, "not_found")
        assert data == {"applies": False, "suggested_amount": None, "currency": "usd", "band": "", "rule": "not_settled"}
    check()
    before = domain_snapshot()
    field, original = disable(space, key)
    check()  # ledger visibility is independent of membership/rail, decisions 260/494
    assert domain_snapshot() == before
    restore(space, field, original)
    check()
    assert domain_snapshot() == before
