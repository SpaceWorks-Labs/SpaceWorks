"""The two deployment switches of the managed-hosting limiter (#187A), both off by default.

* The hosting switch (superadmin console; ``MANAGED_PLANS_ENABLED`` is its optional legacy
  override): plans, trials, recorded hosting billing and fair-use limits, on any install.
* ``MANAGED_BILLING_ONLINE_ENABLED``: online checkout of hosting invoices through the
  platform's own Stripe/Razorpay account. Meaningless unless plans are on.
"""

from contextlib import contextmanager
from contextvars import ContextVar

from django.conf import settings
from django.http import Http404

# Decision 2080: one read of the console switch for a whole multi-space build (the platform dashboard).
_SNAPSHOT = ContextVar("hosting_enabled_snapshot", default=None)


@contextmanager
def hosting_enabled_snapshot():
    """Inside the block, `hosting_enabled` reads the switch once and reuses that answer."""
    token = _SNAPSHOT.set({})
    try:
        yield
    finally:
        _SNAPSHOT.reset(token)


# line-operations-01-r3 F1: the stored hosting type and plan assignment of every space in a multi-space
# build, one query each (loaded on first use), instead of one per space per limit key.
_ROWS = ContextVar("hosting_rows_snapshot", default=None)
MISS = object()


@contextmanager
def hosting_rows_snapshot(space_ids):
    """Inside the block, `hosting_type.stored_type` and `enforcement._assignment` answer these spaces from memory."""
    token = _ROWS.set({"ids": frozenset(space_ids)})
    try:
        yield
    finally:
        _ROWS.reset(token)


def memo_row(kind, space_id):
    """The memoised ``"type"`` (str or None) or ``"plan"`` (assignment or None) of a space, or ``MISS``."""
    memo = _ROWS.get()
    if memo is None or space_id not in memo["ids"]:
        return MISS
    if kind not in memo:
        from .models import SpacePlanAssignment
        from .models_hosting_type import SpaceHostingType

        if kind == "type":
            memo[kind] = dict(SpaceHostingType.objects.filter(makerspace_id__in=memo["ids"])
                              .values_list("makerspace_id", "hosting_type"))
        else:
            memo[kind] = {row.makerspace_id: row for row in
                          SpacePlanAssignment.objects.select_related("plan").filter(makerspace_id__in=memo["ids"])}
    return memo[kind].get(space_id)


def hosting_switch_forced() -> bool:
    """True when the operator set ``MANAGED_PLANS_ENABLED`` (legacy preset): it overrides the console switch."""
    return getattr(settings, "MANAGED_PLANS_ENABLED", None) is not None


def hosting_enabled() -> bool:
    """One switch for plans, fair-use limits, hosting requests and the platform fallbacks (#234).

    The env value, when set, forces the answer; otherwise the superadmin's console switch
    (``PlatformHostingBillingSettings.hosting_enabled``, default off) decides. Never raises:
    an unreachable table or a DB-less caller means "off".
    """
    forced = getattr(settings, "MANAGED_PLANS_ENABLED", None)
    if forced is not None:
        return bool(forced)
    snapshot = _SNAPSHOT.get()
    if snapshot is not None and "value" in snapshot:
        return snapshot["value"]
    try:
        from .models import PlatformHostingBillingSettings

        value = bool(PlatformHostingBillingSettings.objects.filter(pk=1)
                     .values_list("hosting_enabled", flat=True).first())
    except Exception:  # noqa: BLE001 - off is the safe answer
        value = False
    if snapshot is not None:
        snapshot["value"] = value
    return value


def plans_enabled() -> bool:
    return hosting_enabled()


def online_billing_enabled() -> bool:
    return plans_enabled() and bool(getattr(settings, "MANAGED_BILLING_ONLINE_ENABLED", False))


def require_plans_enabled():
    if not plans_enabled():
        raise Http404()


def require_online_billing():
    if not online_billing_enabled():
        raise Http404()


def public_base_url() -> str:
    return str(getattr(settings, "PUBLIC_APP_BASE_URL", "") or "").strip().rstrip("/")
