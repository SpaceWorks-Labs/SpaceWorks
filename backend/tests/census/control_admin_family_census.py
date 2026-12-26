"""Control-plane admin family (decision 621), part 1: live inventory, drift and static credit.

Every mount under /control/ is derived from the resolver the D09/D11 guards already walk. A mount
whose callback carries ``model_admin`` belongs to one ModelAdmin and one URL kind (the contract
unit is ModelAdmin x kind). Only a mount whose contract this family generates is credited; the rest
is a NAMED gap with the missing fact. Credit here is static (kind + registry facts); the contracts
themselves run in ``test_control_admin_census.py`` and ``control_admin_contracts_census.py``.
"""
import ast
import inspect
import textwrap
from dataclasses import dataclass
from functools import lru_cache

from django.contrib import admin
from django.contrib.admin.options import BaseModelAdmin
from django.views.generic import RedirectView

from tests.census.adapters.d09_non_drf import non_drf_operations
from tests.census.input_inventory_census_D09 import operations

STANDARD = ("changelist", "add", "change", "delete", "history")
SITE, CUSTOM, REDIRECT = "site", "custom", "object_redirect"
# Facts a first run may prove underivable are added here with the missing fact; never as a blanket.
# Key: (model label, kind, method or "*").
DERIVATION_GAPS = {}
STATUS_NAMES = frozenset({"status", "access_status"})


@dataclass(frozen=True)
class Mount:
    operation: object
    admin: object
    kind: str

    @property
    def label(self):
        return self.admin.model._meta.label if self.admin is not None else SITE

    @property
    def unit(self):
        return (self.label, self.kind if self.admin is not None else self.operation.name)


def owning_model_admin(callback):
    """The ModelAdmin that owns a mounted view: Django's `model_admin` mark, else the bound method it wraps.

    A custom `get_urls` view goes through `admin_site.admin_view` (no mark), and `method_decorator`
    (e.g. NativeAppRegistrationAdmin.readiness_view) hides the bound method behind `__wrapped__`, so
    every link of the chain is asked for a ModelAdmin `__self__`.
    """
    seen = set()
    while callback is not None and id(callback) not in seen:
        seen.add(id(callback))
        owner = getattr(callback, "model_admin", None) or getattr(callback, "__self__", None)
        if isinstance(owner, BaseModelAdmin):
            return owner
        callback = getattr(callback, "__wrapped__", None)
    return None


def mount_of(op):
    model_admin = owning_model_admin(op.callback)
    if model_admin is None:
        return Mount(op, None, SITE)
    opts = model_admin.model._meta
    prefix = f"admin:{opts.app_label}_{opts.model_name}_"
    suffix = op.name[len(prefix):] if op.name.startswith(prefix) else ""
    if suffix in STANDARD:
        return Mount(op, model_admin, suffix)
    if op.name.endswith("<unnamed>") and getattr(op.callback, "view_class", None) is RedirectView:
        return Mount(op, model_admin, REDIRECT)
    return Mount(op, model_admin, CUSTOM)


@lru_cache(maxsize=1)
def mounts():
    live = {op.key: op for op in (*operations(), *non_drf_operations()) if op.path.startswith("/control/")}
    assert live, "The resolver yields no /control/ mounts"
    return tuple(mount_of(live[key]) for key in sorted(live))


def admin_units():
    """ModelAdmin label -> {kind: [Mount, ...]}, from the live resolver."""
    found = {}
    for mount in mounts():
        if mount.admin is not None:
            found.setdefault(mount.label, {}).setdefault(mount.kind, []).append(mount)
    return found


def static_request():
    from django.test import RequestFactory
    from apps.accounts.models import User
    from apps.accounts.staff_identity import PLATFORM_KIND

    request = RequestFactory().get("/control/")
    request.user = User(username="census-static", is_superuser=True, is_staff=True, is_active=True,
                        account_kind=PLATFORM_KIND, access_status=User.AccessStatus.ACTIVE)
    return request


def custom_actions(model_admin):
    """Names of every changelist action except Django's delete_selected, or (None, reason)."""
    try:
        return sorted(set(model_admin.get_actions(static_request())) - {"delete_selected"}), None
    except Exception as error:  # noqa: BLE001 - an underivable action set is a named gap
        return None, f"{type(error).__name__}: {error}"


def static_gap(mount):
    """The missing fact that keeps this mount out of the generated family, or None."""
    if mount.admin is None:
        return ("site-level /control/ view: it has no ModelAdmin form, URL kind or sample row to "
                "generate a contract from")
    if mount.kind == CUSTOM:
        return (f"custom ModelAdmin view {mount.operation.name}: its command, effect and audit "
                "oracle are not derivable from the registry")
    method = mount.operation.method
    if mount.kind == "changelist" and method == "POST":
        actions, error = custom_actions(mount.admin)
        if error:
            return "changelist actions are not derivable statically: " + error
        if actions:
            return ("changelist action(s) " + ", ".join(actions) + ": the per-action effect and audit "
                    "oracle is not derivable from the registry (only confirmation/refusal is)")
    return DERIVATION_GAPS.get((mount.label, mount.kind, method)) or DERIVATION_GAPS.get(
        (mount.label, mount.kind, "*"))


@lru_cache(maxsize=1)
def partition():
    """(credited {key: Mount}, gaps {key: fact}); exhaustive and disjoint over every /control/ mount."""
    credited, gaps = {}, {}
    for mount in mounts():
        fact = static_gap(mount)
        if fact:
            assert fact.strip() and "\n" not in fact, mount.operation.key
            gaps[mount.operation.key] = fact
        else:
            credited[mount.operation.key] = mount
    assert set(credited).isdisjoint(gaps) and len(credited) + len(gaps) == len(mounts())
    return credited, gaps


def credited_keys():
    return frozenset(partition()[0])


def credited_identities():
    """D11 mount identities (template, name, method, owner) of the credited mounts."""
    from tests.census.completion_contracts_census_D11 import identity
    return frozenset(identity(mount.operation) for mount in partition()[0].values())


def drift():
    """Both directions of the registry <-> mount join; an empty dict means no drift."""
    problems = {}
    live = {(m.operation.name, m.operation.method) for m in mounts() if m.admin is not None}
    registry = admin.site._registry
    missing = []
    for model, model_admin in registry.items():
        opts = model._meta
        for kind in STANDARD:
            for method in ("POST", "PUT", "PATCH", "DELETE"):
                if (f"admin:{opts.app_label}_{opts.model_name}_{kind}", method) not in live:
                    missing.append(f"{opts.label}:{kind}:{method}")
    if missing:
        problems["registered_model_without_mount"] = sorted(missing)
    orphans = [m.operation.key for m in mounts() if m.admin is not None
               and registry.get(m.admin.model) is not m.admin]
    if orphans:
        problems["mount_without_registered_model_admin"] = orphans
    mixed = [m.operation.key for m in mounts() if m.admin is None and m.operation.name.startswith(
        tuple(f"admin:{o.app_label}_{o.model_name}_" for o in (model._meta for model in registry)))]
    if mixed:
        problems["site_mount_that_belongs_to_a_model_admin"] = mixed
    unnamed = [m.operation.key for m in mounts() if m.kind == REDIRECT and m.admin is None]
    if unnamed:
        problems["unnamed_redirect_without_admin"] = unnamed
    return problems


def status_mutations(func):
    """Direct status writes (attribute assignment or queryset update) inside an admin action."""
    try:
        tree = ast.parse(textwrap.dedent(inspect.getsource(inspect.unwrap(func))))
    except (OSError, TypeError, SyntaxError):
        return None
    found = []
    for node in ast.walk(tree):
        targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(
            node, ast.AugAssign) else []
        targets = [inner for target in targets
                   for inner in (target.elts if isinstance(target, ast.Tuple) else [target])]  # `a.x, a.y = ...`
        found += [f"line {node.lineno}: .{t.attr} = ..." for t in targets
                  if isinstance(t, ast.Attribute) and t.attr in STATUS_NAMES]
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "update":
            found += [f"line {node.lineno}: update({k.arg}=...)" for k in node.keywords if k.arg in STATUS_NAMES]
    return found
