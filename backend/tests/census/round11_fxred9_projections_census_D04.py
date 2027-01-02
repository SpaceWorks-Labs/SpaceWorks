"""Renewal projections use stored values at calendar boundaries."""
from decimal import Decimal
from types import SimpleNamespace as NS

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def forecast(invoke, case, patch):
    end = case.bounds[1]
    plan = NS(currency="USD", renewal_price=Decimal("25.00"))
    terms = (NS(price=Decimal("0.00"), currency="INR", plan=plan), NS(price=None, currency="", plan=plan))
    for at in (end - EDGE, end, end + EDGE):
        freeze(patch, at)
        assert [invoke(term) for term in terms] == [("INR", Decimal("0.00")), ("USD", Decimal("25.00"))]


def renewal_label(invoke, case, patch):
    from django.utils.translation import override

    end = case.bounds[1]
    examples = {"Membership renewal: Day Access": "Membership renewal: Day Access",
                "": "Membership renewal", "Legacy term": "Legacy term"}
    with override("en"):
        for at in (end - EDGE, end, end + EDGE):
            freeze(patch, at)
            assert {label: invoke(label) for label in examples} == examples


def pending_review(invoke, case, patch):
    from apps.makerspaces.models import MembershipTerm

    world, end = mk_world(case), case.bounds[1]
    membership = world.term.membership
    assert not invoke(object(), membership)
    MembershipTerm.objects.filter(pk=world.term.pk).update(renewal_credit_review_at=end)
    for at in (end - EDGE, end, end + EDGE):
        freeze(patch, at)
        assert invoke(object(), membership) is True


def review_details(invoke, case, patch):
    from django.utils import timezone
    from rest_framework.settings import api_settings

    from apps.admin_api.serializers_membership_plans import MembershipTermSerializer
    from apps.makerspaces.models import MembershipTerm

    world, end = mk_world(case), case.bounds[1]
    assert invoke(MembershipTermSerializer(), world.term) is None
    MembershipTerm.objects.filter(pk=world.term.pk).update(renewal_credit_review_at=end)
    world.term.refresh_from_db()
    with timezone.override("UTC"):
        for at in (end - EDGE, end, end + EDGE):
            freeze(patch, at)
            stamp = end.isoformat().replace("+00:00", "Z") if api_settings.DATETIME_FORMAT == "iso-8601" else end
            assert invoke(MembershipTermSerializer(), world.term) == {
                "requested_at": stamp, "candidates": [], "can_resolve": False,
            }


def review_hold(invoke, case, patch):
    from apps.audit.models import AuditLog

    end = case.bounds[1]
    for at in (end - EDGE, end, end + EDGE):
        world = mk_world(case)
        freeze(patch, at)
        assert invoke(world.term, world.actor) is None
        world.term.refresh_from_db()
        assert world.term.renewal_credit_review_at == at
        assert AuditLog.objects.filter(makerspace=world.space, action="membership.renewal_credit_review_opened",
                                       target_id=str(world.term.pk), actor=world.actor).count() == 1


CASES = {
    key(module, operation): callable_case(key(module, operation), exercise)
    for module, operation, exercise in (
        ("operations.reports_membership_l4_terms", "renewal_forecast_basis", forecast),
        ("payments.subjects", "render_renewal_snapshot", renewal_label),
        ("makerspaces.views_self_service", "MembershipAccountSerializer.get_renewal_credit_review_pending", pending_review),
        ("admin_api.serializers_membership_plans", "MembershipTermSerializer.get_renewal_credit_review", review_details),
        ("makerspaces.membership_renewal_credit", "_hold", review_hold),
    )
}
DATABASE_CASES = set(CASES) - {key("operations.reports_membership_l4_terms", "renewal_forecast_basis"),
                               key("payments.subjects", "render_renewal_snapshot")}
