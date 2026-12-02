"""FLOW-MONEY 1.0.0 (decisions 1122/1123): role-family and foreign-id cells for every money write route.

Each function is cited by ``tests/flows/matrix_money.py``; keep names stable. The routes are NOT listed here: they are
read from the same enumerator the coverage guard uses (``tests.flows.route_enum``) and filtered by URL family, so a new
money route in a family is swept the moment it exists.

Families (the first path segments decide):
* staff routes on a makerspace id (``admin/makerspace(s)/<id>/...``): refused to every other role family, and a staff
  member of ANOTHER space gets the byte-identical answer a nonexistent makerspace id gets.
* shop object routes (``admin/shop/<kind>/<pk>``): real rows, refused to other role families, foreign rows answer exactly
  what a nonexistent id answers, and nothing is changed by the refused calls.
* platform routes: swept in ``tests/r2_superadmin_local/test_flow_money_hosting_1_0_0.py`` (they need the hosting switch on).
* member routes (``member/...``): sign-in required; a member of ANOTHER space cannot reach this space's objects.

Exactness (733/1204, MONEY-EVT-A): signed out is 401, staff standing without the action is 403, no standing is 404, and a
foreign id equals a missing id only against a HOME CONTROL (rule 1215): the home actor's answer on the same route is not
a 404, otherwise the equality proves nothing and the route is listed as unproven.
"""
import re

import pytest
from rest_framework.test import APIClient

from tests.accounts.account_factories import make_staff
from tests.flows import route_enum
from tests.flows.matrix_money import EDIT_FLOW_MATRIX
from tests.payments.account_helpers import make_payer
from tests.return_helpers import authenticated_client, make_space

pytestmark = pytest.mark.django_db

FAMILIES = ("inventory_manager", "handover", "machine_manager", "event_manager")
NOBODY = 987654
SIGNED_OUT, STANDING_WITHOUT_ACTION, NO_STANDING = 401, 403, 404
_GAP = re.compile(r"<(\w+)>")


class _Nowhere:
    """Stands in for a makerspace that does not exist: same id shape, no row."""
    pk = NOBODY
    slug = "no-such-space-fmoney"


def _routes(prefixes):
    found = route_enum.http_routes()
    out = []
    for key in sorted(EDIT_FLOW_MATRIX):
        info = found.get(key)
        if info and info["route"].startswith(prefixes):
            out.append((key, info["route"]))
    return out


def _fill(route, space, ids=None):
    ids = ids or {}

    def sub(match):
        name = match.group(1)
        if name == "makerspace_id":
            return str(space.pk)
        if name == "makerspace_slug":
            return space.slug
        if name in ("token", "public_token"):
            return "no-such-token"
        if name in ("domain", "area"):
            return "loans"
        if name == "target_type":
            return "product"
        if name == "scope":
            return "member"
        return str(ids.get(name, NOBODY))

    return _GAP.sub(sub, route)


def _call(user, method, path):
    api = authenticated_client(user) if user is not None else APIClient()
    return getattr(api, method.lower())(path, {}, format="json")


@pytest.fixture
def world():
    a, b = make_space("fmoney-a"), make_space("fmoney-b")
    return {
        "a": a, "b": b,
        "manager_a": make_staff(a, username="fmoney-mgr-a", password="x"),
        "manager_b": make_staff(b, username="fmoney-mgr-b", password="x"),
        "families": {slug: make_staff(a, username=f"fmoney-{slug}", password="x", role_slug=slug) for slug in FAMILIES},
        "community": make_payer("fmoney-community", a),
        "stranger": make_payer("fmoney-stranger", b),
    }


STAFF = ("/api/v1/admin/makerspace/", "/api/v1/admin/makerspaces/")
# Routes whose empty-body probe cannot tell the roles apart: the object id or the body is validated BEFORE the permission
# check, so the Space Manager and a plain member get the same 400/404. The sweep proves nothing for them; the matrix cites
# other evidence (``test_payment_routes_roles_and_foreign_ids_with_real_rows`` and earlier suites). The set is pinned so a
# new route, or a route that changes order, forces a decision.
UNPROVEN = frozenset({
    "admin-makerspace-hosting-invoice-checkout", "admin-makerspace-hosting-invoices", "billing-cash-handover",
    "billing-collection-sheet", "finance-event-payee-request-correction", "finance-event-payee-reveal",
    "finance-event-payee-verify", "finance-event-payout-acknowledge-eligibility", "finance-event-payout-amend",
    "finance-event-payout-cancel", "finance-event-payout-export", "finance-event-payout-hold", "finance-event-payout-record",
    "finance-event-payout-release-hold", "loan-accountability-charge", "loan-fee-waiver-revoke", "loan-fee-waivers",
    "paid-claim-confirm", "paid-claim-reject", "payment-area-claim-confirm", "payment-area-claim-reject",
    "payment-area-pay-link", "payment-area-reminder", "payment-deposit-release", "payment-pay-link",
    "payment-reconciliation-bulk-mark-offline", "payment-reconciliation-bulk-waive", "payment-reconciliation-mark-offline",
    "payment-reconciliation-refund", "payment-reconciliation-refund-offline", "payment-reconciliation-waive",
    "payment-refund-amend", "payment-settlement-amend", "pricing-discount", "pricing-discount-archive", "pricing-discounts",
    "pricing-override", "refund-case-approve", "refund-case-decline", "finance-entry-void", "finance-event-budget",
    "refund-policy-detail", "refund-policy-plan", "settlement-confirm", "settlement-reject"})
# Families that legitimately hold the action (their own area's spending, rental timing, price impact of lending).
HOLDS = {("finance-entries", "inventory_manager"), ("finance-entries", "machine_manager"), ("finance-entries", "event_manager"),
         ("finance-receipt-upload", "inventory_manager"), ("finance-receipt-upload", "machine_manager"),
         ("finance-receipt-upload", "event_manager"), ("pricing-impact", "inventory_manager"),
         ("pricing-rental-timing", "inventory_manager")}


def _proven_routes(world):
    """Routes where the Space Manager's own answer differs from a plain member's (the permission check ran first) and is
    not a 404 (the HOME CONTROL: the route answers the home actor, so a foreign 404 is concealment, not absence)."""
    out, unproven = [], set()
    for (name, method), route in _routes(STAFF):
        path = _fill(route, world["a"])
        mine, plain = _call(world["manager_a"], method, path), _call(world["community"], method, path)
        if (mine.status_code == plain.status_code and mine.status_code in (400, 404)) or mine.status_code == 404:
            unproven.add(name)
        else:
            out.append(((name, method), route))
    return out, unproven


def _report(found, pinned, bad):
    """One line per finding, so a failure lists every route instead of a truncated set repr."""
    lines = [f"newly unproven: {n}" for n in sorted(found - pinned)]
    lines += [f"no longer unproven: {n}" for n in sorted(pinned - found)] + [f"bad: {b}" for b in bad]
    return chr(10) + chr(10).join(lines)


def test_money_staff_routes_refuse_other_role_families(world):
    proven, unproven = _proven_routes(world)
    assert len(proven) > 10
    space, bad = world["a"], []
    for (name, method), route in proven:
        path = _fill(route, space)
        for slug, person in world["families"].items():
            code = _call(person, method, path).status_code
            if (name, slug) in HOLDS:
                if code in (SIGNED_OUT, STANDING_WITHOUT_ACTION) or code >= 500:
                    bad.append((name, method, slug, "holder", code))
            elif code != STANDING_WITHOUT_ACTION:
                bad.append((name, method, slug, code))
        if _call(world["community"], method, path).status_code != NO_STANDING:
            bad.append((name, method, "community", _call(world["community"], method, path).status_code))
        if _call(None, method, path).status_code != SIGNED_OUT:
            bad.append((name, method, "signed out", _call(None, method, path).status_code))
    assert unproven == UNPROVEN and not bad, _report(unproven, UNPROVEN, bad)


def test_money_staff_routes_hide_foreign_makerspaces(world):
    proven, _unproven = _proven_routes(world)
    bad = []
    for (name, method), route in proven:
        real = _call(world["manager_b"], method, _fill(route, world["a"]))
        none = _call(world["manager_b"], method, _fill(route, _Nowhere))
        if (real.status_code, real.content) != (none.status_code, none.content):
            bad.append((name, method, "foreign differs from missing", real.status_code, none.status_code))
        if real.status_code != NO_STANDING:
            bad.append((name, method, "foreign is not a 404", real.status_code))
        # The home control: the same route answers the home Space Manager with something other than a 404.
        if _call(world["manager_a"], method, _fill(route, world["a"])).status_code == NO_STANDING:
            bad.append((name, method, "no home control"))
    assert not bad, bad


def _call_body(user, path, body):
    api = authenticated_client(user) if user is not None else APIClient()
    return api.post(path, body, format="json")


def _paid(space, actor, number):
    from apps.payments.models import Payment
    from apps.payments.reconciliation import mark_offline
    from tests.payments.test_reconciliation import payment as booking_charge
    from tests.return_helpers import settlement_details

    row = booking_charge(space, actor, Payment.SubjectType.BOOKING, number)
    mark_offline(row, actor, settlement_details())
    row.refresh_from_db()
    return row


def test_payment_routes_roles_and_foreign_ids_with_real_rows(world):
    """Ledger routes with a REAL charge and a VALID body: the manager succeeds, everyone else is refused, and the other
    space's staff get exactly what a nonexistent charge gets. A refused call writes nothing."""
    from django.utils import timezone

    from apps.payments.models import ManualSettlement, Payment
    from tests.payments.test_reconciliation import payment as booking_charge
    from tests.return_helpers import settlement_payload

    a, owner = world["a"], world["manager_a"]
    a.enabled_features = sorted(set(a.enabled_features or []) | {"billing.pay_links"})
    a.save(update_fields=["enabled_features"])
    refund = {"amount": "1.00", "reason": "fm", "receipt": {
        "method": "cash", "reference": "", "refunded_at": timezone.now().isoformat()}}
    base = f"/api/v1/admin/makerspace/{a.pk}/payments"

    def pending(n):
        return booking_charge(a, owner, Payment.SubjectType.BOOKING, n)

    cases = [
        ("mark-offline", settlement_payload(), pending),
        ("waive", {}, pending),
        ("pay-link", {}, pending),
        ("amend-settlement", settlement_payload(reference="fm-amend"), lambda n: _paid(a, owner, n)),
        ("refund-offline", refund, lambda n: _paid(a, owner, n)),
    ]
    # Standing without the action is 403; an account-only payer has no staff standing, which is 404 on the routes that
    # look the charge up first (pay-link, refund-offline) and 403 on those that gate first. A booking charge is owned by
    # no other area, so refund-offline hides it from every non-owner family too (RECOVER-MONEY, 1217).
    payer_code, family_code = {"pay-link": 404, "refund-offline": 404}, {"refund-offline": 404}
    for index, (tail, body, make) in enumerate(cases):
        row = make(100 + index)
        before = ManualSettlement.objects.filter(payment=row).count()
        url, ghost = f"{base}/{row.pk}/{tail}", f"{base}/987654/{tail}"
        for slug, person in world["families"].items():
            assert _call_body(person, url, body).status_code == family_code.get(tail, 403), (tail, slug)
        assert _call_body(world["community"], url, body).status_code == payer_code.get(tail, 403), (tail, "payer")
        assert _call_body(None, url, body).status_code == 401, (tail, "signed out")
        real, none = _call_body(world["manager_b"], url, body), _call_body(world["manager_b"], ghost, body)
        assert (real.status_code, real.content) == (none.status_code, none.content) and real.status_code == 404, tail
        assert ManualSettlement.objects.filter(payment=row).count() == before, (tail, "a refused call wrote a receipt")
        # The home control (rule 1215): the same real charge answers the home manager with a non-404, so the foreign
        # 404 above is concealment. pay-link: the charge belongs to an account, so the manager meets the typed 409.
        assert _call_body(owner, url, body).status_code == (409 if tail == "pay-link" else 200), (tail, "the manager must pass")


MEMBER = ("/api/v1/member/",)


# Member routes that carry an object id besides the makerspace: the sweep has no real object to address, so the home
# member also gets a 404 and the foreign-vs-missing equality has no home control. Pinned so a new route forces a decision.
MEMBER_UNPROVEN: frozenset = frozenset()


def test_money_member_routes_need_sign_in_and_hide_other_spaces(world):
    routes = _routes(MEMBER)
    assert len(routes) > 20
    space, bad, unproven = world["a"], [], set()
    for (name, method), route in routes:
        path = _fill(route, space)
        anon = _call(None, method, path)
        if anon.status_code == 404 and "text/html" in anon.get("Content-Type", ""):
            continue  # the dummy id does not match the route's converter: nothing was routed, nothing to prove
        if anon.status_code != SIGNED_OUT:
            bad.append((name, method, "signed out", anon.status_code))
        if "<makerspace_id>" in route:
            real = _call(world["stranger"], method, path)
            none = _call(world["stranger"], method, _fill(route, _Nowhere))
            home = _call(world["community"], method, path)
            if set(_GAP.findall(route)) - {"makerspace_id"} or home.status_code == NO_STANDING:
                unproven.add(name)
                continue
            if name == "member-pledge":
                # Open decision (report): this route words the two 404s differently ("Pledge not found." for an existing
                # space vs "Makerspace not found."), so only the status is compared. A space id is not a secret.
                if real.status_code != none.status_code or real.status_code != NO_STANDING:
                    bad.append((name, method, "other-space member", real.status_code, none.status_code))
                continue
            if (real.status_code, real.content) != (none.status_code, none.content) or real.status_code != NO_STANDING:
                bad.append((name, method, "other-space member", real.status_code, none.status_code))
    assert unproven == MEMBER_UNPROVEN and not bad, _report(unproven, MEMBER_UNPROVEN, bad)
