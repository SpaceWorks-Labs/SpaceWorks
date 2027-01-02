"""Round 11 round-8 (``r8``) shared helpers: effect oracles and loan / member builders (decisions 760, 832).

``effect(call, changed)`` adapts a SWEEP (a function that reports counters, not ids, and moves the row it handled) to the
``liveness`` contract of ``round11_r5_world_census_D04``: a fresh row per probe clock (``per_probe=True``), the real function
runs at the probe clock, and the row is "reported" exactly when its own state changed - so rows left behind by an earlier
probe never leak into the verdict.
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r5_world_census_D04 import MODES, ZERO, liveness, make

EDGE_DAY = timedelta(microseconds=1)
MODES.setdefault("never", (False, False, False))
MODES.setdefault("always", (True, True, True))


def effect(call, changed=None):
    """``call(invoke, tenant, at, row)`` runs the sweep; the row counts as reported when ``changed(fresh_row)``
    (``changed=None``: when the sweep DELETED the row)."""
    def run(invoke, tenant, at, row):
        call(invoke, tenant, at, row)
        if changed is None:
            return [] if type(row).objects.filter(pk=row.pk).exists() else [row.pk]
        row.refresh_from_db()
        return [row.pk] if changed(row) else []
    return run


def product_of(tenant):
    return getattr(tenant.world, "base", tenant.world).objects["product"]


def new_user(prefix="r8"):
    from apps.accounts.models import User
    return User.objects.create_user(username=f"{prefix}-{uuid4().hex[:12]}", email=f"{uuid4().hex[:12]}@example.test")


def label():
    return "Census-" + uuid4().hex[:10]


def loan(tenant, value, *, field="return_due_at", status="issued", **extra):
    """An issued loan (a HardwareRequest with a captured requester name) whose ``field`` is stored at ``value``."""
    from apps.hardware_requests.models import HardwareRequest
    values = {"makerspace": tenant.space, "requester": tenant.member, "status": status, "requester_name": label(),
              "issued_at": value - timedelta(days=2) if status != "accepted" else None}
    values.update(extra)
    values[field] = value
    return HardwareRequest.objects.create(**values)


def term_of_new_member(tenant, value, *, ends=True, max_active=7, **extra):
    """A fresh member with one active term on a plan that caps active loans at ``max_active``; ``value`` is the end
    (``ends=True``: started 30 days earlier) or the start (``ends=False``: ends 30 days later)."""
    from apps.makerspaces.models import MakerspaceMembership, MembershipPlan, MembershipTerm
    from tests.fixed_roles.helpers import assign_builtin_roles
    member = new_user()
    membership = assign_builtin_roles(member, tenant.space, "member")
    plan = MembershipPlan.objects.create(makerspace=tenant.space, name="r8-" + uuid4().hex[:6], interval="monthly",
                                         amount=0, loan_max_active=max_active)
    start, end = (value - timedelta(days=30), value) if ends else (value, value + timedelta(days=30))
    term = MembershipTerm.objects.create(membership=MakerspaceMembership.objects.get(pk=membership.pk), plan=plan,
                                         starts_at=start, ends_at=end, **extra)
    term.borrower, term.membership_row = member, term.membership
    return term


__all__ = ["EDGE_DAY", "MODES", "ZERO", "effect", "fill", "label", "liveness", "loan", "make", "new_user", "product_of", "term_of_new_member"]
