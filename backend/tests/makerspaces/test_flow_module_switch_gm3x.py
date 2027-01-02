"""GAP-MEMBER3B (1150, 1169): module install / uninstall over HTTP with live money, exact statuses.

Uninstalling clears the key only (rows kept), so a term and the debt recorded for it must survive the round trip.
"""
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.makerspaces.membership_plan_services import create_term
from apps.makerspaces.models import MembershipPlan, MembershipTerm
from apps.makerspaces.module_install import apply_profile, install_module
from apps.makerspaces.module_profiles import MINIMAL
from apps.payments.models import Payment
from tests.fixed_roles.helpers import staff_account
from tests.makerspaces.test_membership_plans import member
from tests.return_helpers import authenticated_client, make_space

pytestmark = pytest.mark.django_db(transaction=True)


def _url(name, space_pk):
    return reverse(name, args=[space_pk])


def _post(client, name, space_pk, body):
    return client.post(_url(name, space_pk), body, format="json")


def _space_with_membership(slug):
    space = make_space(slug)
    apply_profile(space, MINIMAL)
    install_module(space, "membership")
    space.refresh_from_db()
    space.enabled_features = sorted(set(space.enabled_features) | {"charges.enabled", "charges.membership"})
    space.save(update_fields=["enabled_features"])
    return space


def test_uninstalling_membership_keeps_a_live_term_and_its_debt_and_reinstalling_restores_the_surface():
    space = _space_with_membership("gm3x-mod-money")
    manager = staff_account(space, "gm3x-mod-money-sm", "space_manager")
    holder = member("gm3x-mod-money", space)
    plan = MembershipPlan.objects.create(makerspace=space, name="Paid", interval="custom_days", custom_days=30,
                                         amount=Decimal("25.00"), currency="usd")
    term = create_term(manager, holder, plan, starts_at=datetime(2026, 10, 21, 12, tzinfo=UTC), price=Decimal("25.00"))
    terms, payments = MembershipTerm.objects.count(), Payment.objects.count()
    assert terms == 1
    client = authenticated_client(manager)

    off = _post(client, "admin-module-uninstall", space.pk, {"key": "membership"})
    assert off.status_code == 200, off.content
    assert off.data["uninstalled"] == ["membership"]
    space.refresh_from_db()
    assert "membership" not in space.enabled_modules
    assert (MembershipTerm.objects.count(), Payment.objects.count()) == (terms, payments)
    assert MembershipTerm.objects.get(pk=term.pk).price == Decimal("25.00")
    changed = AuditLog.objects.filter(action="makerspace.capabilities_changed", makerspace=space, actor=manager)
    assert changed.count() == 1

    again = _post(client, "admin-module-uninstall", space.pk, {"key": "membership"})
    assert again.status_code == 200 and again.data["uninstalled"] == []

    on = _post(client, "admin-module-install", space.pk, {"key": "membership"})
    assert on.status_code == 200, on.content
    assert on.data["installed"] == ["membership"]
    assert _post(client, "admin-module-install", space.pk, {"key": "membership"}).data["installed"] == []
    assert AuditLog.objects.filter(action="makerspace.capabilities_changed", makerspace=space, actor=manager).count() == 2
    assert (MembershipTerm.objects.count(), Payment.objects.count()) == (terms, payments)


def test_an_unknown_key_and_a_missing_key_are_refused_400_and_change_nothing():
    space = make_space("gm3x-mod-bad")
    manager = staff_account(space, "gm3x-mod-bad-sm", "space_manager")
    before = list(space.enabled_modules)
    client = authenticated_client(manager)
    unknown = _post(client, "admin-module-install", space.pk, {"key": "no-such-module"})
    assert unknown.status_code == 400, unknown.content
    assert "Unknown module" in unknown.data["detail"]
    unknown_off = _post(client, "admin-module-uninstall", space.pk, {})
    assert unknown_off.status_code == 400, unknown_off.content
    space.refresh_from_db()
    assert list(space.enabled_modules) == before


def test_a_member_a_foreign_manager_and_an_unknown_space_never_reach_the_body_and_change_nothing():
    space, other = make_space("gm3x-mod-auth"), make_space("gm3x-mod-auth-b")
    plain = member("gm3x-mod-auth", space).user
    foreign = staff_account(other, "gm3x-mod-auth-b-sm", "space_manager")
    before = list(space.enabled_modules)
    for name in ("admin-module-install", "admin-module-uninstall"):
        for actor in (plain, foreign):
            response = _post(authenticated_client(actor), name, space.pk, {"key": "no-such-module"})
            assert response.status_code == 404, (name, actor.username, response.content)
        ghost = _post(authenticated_client(foreign), name, 10**9, {"key": "no-such-module"})
        assert ghost.status_code == 404
        assert _post(APIClient(HTTP_HOST="localhost"), name, space.pk, {"key": "x"}).status_code == 401
    space.refresh_from_db()
    assert list(space.enabled_modules) == before
