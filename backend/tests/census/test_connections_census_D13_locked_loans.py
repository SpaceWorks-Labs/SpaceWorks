"""The live lending checks gate disclosure of a read-only fence."""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.hardware_requests.models import HardwareRequest, PublicToolLoan
from apps.hardware_requests.models_loans import LoanWaitlistEntry
from apps.space_controls.services_access import lift_read_only, set_read_only
from tests.census.inventory_census_D07 import MISSING, clients_for
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.shadow_census_D13 import shadow_cycle
from tests.census.switches_census_D13 import world
from tests.census.test_connections_census_D13_locked_inventory import LOCKED, MISSING_TARGET, read_only_probe
from tests.fixed_roles.helpers import staff_account
from tests.rbac_f6_helpers import community_member
from tests.return_helpers import make_issue_evidence, make_product

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_lending]
AUTHORITY = "apps/tenant_migration/http_tenant_authority"
CASES = (
    (AUTHORITY + ".py", "_member_renew", "request_workflow", "member-loan-renew"),
    (AUTHORITY + ".py", "_member_renew", "feature:loans.renewals", "member-loan-renew"),
    (AUTHORITY + ".py", "_member_withdraw", "request_workflow", "member-request-withdraw"),
    (AUTHORITY + ".py", "_member_withdraw", "feature:loans.enabled", "member-request-withdraw"),
    (AUTHORITY + ".py", "_member_withdraw", "feature:loans.withdrawals", "member-request-withdraw"),
    (AUTHORITY + ".py", "_staff_loan", "feature:loans.renewals", "staff-loan-renew"),
    (AUTHORITY + "_loans.py", "_direct_issue", "feature:inventory.self_checkout", "direct-loans"),
    (AUTHORITY + "_loans.py", "_direct_return", "feature:inventory.self_checkout", "direct-loan-return"),
    (AUTHORITY + "_loans.py", "_waitlist_join", "feature:loans.waitlist", "member-loan-waitlist"),
    (AUTHORITY + "_loans.py", "_waitlist_leave", "request_workflow", "member-loan-waitlist-leave"),
    (AUTHORITY + "_loans.py", "_waitlist_leave", "feature:loans.enabled", "member-loan-waitlist-leave"),
)


@pytest.mark.parametrize("path,reader,upstream,route", CASES, ids=[
    f"{reader}-{upstream}" for _, reader, upstream, _ in CASES
])
def test_locked_loan_commands_hide_the_fence_when_the_lending_switch_is_off(path, reader, upstream, route):
    space = world("d13-locked-loans", {"membership"}, features={
        "loans.renewals", "loans.withdrawals", "loans.waitlist", "inventory.self_checkout",
    })
    root = User.objects.get(username="d13-settings-root")
    borrower = community_member(space, "locked-loan-borrower").user
    manager = staff_account(space, "d13-locked-loan-manager", "space_manager")
    actor = borrower if route.startswith("member-") else manager
    sender = clients_for(actor, space)["browser"].post
    requests = HardwareRequest.objects.filter(makerspace=space, requester=borrower)
    product = make_product(space, "Retained item", total_quantity=0, available_quantity=0)
    status = {"member-request-withdraw": "pending_approval", "direct-loan-return": "returned"}.get(route, "issued")
    loan_request = HardwareRequest.objects.create(
        makerspace=space, requester=borrower, requester_username=borrower.username, status=status,
        return_due_at=timezone.now() + timedelta(days=2),
    )
    entries = LoanWaitlistEntry.objects.filter(makerspace=space, user=borrower)
    direct_loans = PublicToolLoan.objects.filter(makerspace=space, requester=borrower)
    args, body = [space.pk, loan_request.pk], {}
    if route == "member-loan-waitlist":
        args, body = [space.pk], {"product_id": product.pk, "quantity": 1}
    elif route == "member-loan-waitlist-leave":
        entry = LoanWaitlistEntry.objects.create(makerspace=space, user=borrower, product=product, quantity=1)
        args = [space.pk, entry.pk]
    elif route == "direct-loans":
        evidence = make_issue_evidence(space, manager)
        args, body = [space.pk], {"borrower_id": borrower.pk, "evidence_id": evidence.pk,
                                   "items": [{"product_id": product.pk, "quantity": 1}]}
    elif route == "direct-loan-return":
        # Open returns are deliberately independent of the intake switch.
        # A completed loan reaches the retained-history authority check.
        loan = PublicToolLoan.objects.create(makerspace=space, requester=borrower, request=loan_request,
                                             target_type="direct", target_id=loan_request.pk,
                                             target_label=product.name, source="admin_direct", status="returned")
        args = [loan.pk]
    url = reverse("hardware_requests:" + route, args=args)
    absent = reverse("hardware_requests:" + route, args=[*args[:-1], MISSING])
    readers = {(path, reader)}
    retained = (requests, entries, direct_loans)

    def call():
        return read_only_probe(sender, url, absent, body)

    def fenced_call():
        set_read_only(root, space.pk, "D13 locked lending proof")
        try:
            return call()
        finally:
            lift_read_only(root, space.pk)

    if upstream == "feature:loans.enabled":
        from tests.census.creator_observations_census_D01 import snapshot

        before = snapshot(retained)
        shadow_cycle(space, upstream, lambda _space, _key: fenced_call(),
                     expected_on=LOCKED, expected_off=MISSING_TARGET, readers=readers)
        assert snapshot(retained) == before
    else:
        reader_cycle(space, upstream, fenced_call, expected_on=LOCKED, expected_off=MISSING_TARGET,
                     readers=readers, retained=retained)
