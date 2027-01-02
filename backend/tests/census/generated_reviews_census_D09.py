"""Reviewed source projections for the D09 plan compiler, each re-derived from current source.

Every projection here only REMOVES a blanket refusal for a named, reviewed shape; the shape is
re-read from the live source on every collection and any drift refuses with a named SourceGap.
Nothing here marks a mount proven: a compiled plan still has to pass the executed prove() path.
"""
import ast
import inspect
import sys
from functools import reduce
from pathlib import Path

from tests.census.generated_decorators_census_D09 import derive
from tests.census.generated_source_census_D11 import SourceGap, literal as shared_literal, sites, tree

# --- 1. owning-helper graph bound -----------------------------------------------------------------
DEFAULT_GRAPH_BOUND = 96
# The bound counts helper INVOCATIONS (a helper reached from many call sites is walked per site, which
# the effect multiplicity oracles need). These owners fan out through shared page/website/loan helpers
# that carry no persistence of their own beyond what the plan counts; every invocation is still walked.
# An owner not listed keeps 96, and a listed owner that grows past its bound refuses again.
REVIEWED_GRAPH_BOUNDS = {
    "apps.events.views_loan_context.EventLoanContextView": 384,
    "apps.events.views_website_admin.EventWebsiteView": 384,
    "apps.events.views_website_admin.EventWebsiteDelayView": 384,
    "apps.events.views_website_admin.EventWebsiteReleaseView": 384,
    "apps.makerspaces.public_page_editor_views.PagePreviewView": 384,
    "apps.makerspaces.public_page_asset_views.PageAssetsView": 384,
    "apps.makerspaces.public_stats_settings_views.PublicStatsSettingsView": 384,
    "apps.bookings.views_loan_context.BookingLoanContextView": 384,
    "apps.events.views_website_admin.EventWebsiteAssetView": 384,
    "apps.makerspaces.public_page_editor_views.PageEditorView": 384,
    "apps.admin_api.views_inventory_images.InventoryProductImageView": 384,
    "apps.admin_api.views_machine_image.MachineImageView": 384,
    "apps.admin_api.views_makerspace_images.MakerspaceCoverImageView": 384,
    "apps.admin_api.views_makerspace_images.MakerspaceLogoImageView": 384,
    "apps.events.views_admin_image.EventImageView": 384,
    "apps.events.views_certificate_templates.EventCertificateTemplateView": 384,
    "apps.events.views_series_image.EventSeriesImageView": 384,
    "apps.payments.donations.views_sponsor_logo.SponsorLogoView": 384,
    "apps.shop.views_staff_images.ShopProductImageView": 384,
}


def declared_graph_bound(owner):
    """The widest bound any reviewed service-effect declaration of this owner asks for (0 when none).

    Decision 944: a declaration may name `graph_bound` (97..768, validated by Effect itself). The walk still visits and
    records every invocation; an owner that outgrows its declared bound refuses again, exactly like a listed owner.
    """
    from tests.census.generated_service_effects_census_D09 import EFFECTS

    prefix = owner + "|"
    return max((effect.graph_bound for key, effect in EFFECTS.items() if key.startswith(prefix)), default=0)


def graph_bound(cls):
    owner = f"{cls.__module__}.{cls.__name__}"
    return max(REVIEWED_GRAPH_BOUNDS.get(owner, DEFAULT_GRAPH_BOUND), declared_graph_bound(owner))


# --- 2. application decorators ---------------------------------------------------------------------
def _module_of(code, function):
    # `@wraps` copies __module__ from the WRAPPED function; the wrapper's own globals name the decorator module.
    name = getattr(function, "__globals__", {}).get("__name__")
    if name in sys.modules:
        return sys.modules[name]
    return next((module for module in tuple(sys.modules.values())
                 if getattr(module, "__file__", None) == code.co_filename), None)


def project_decorator(code, function=None):
    """Admit an application wrapper through the ONE generic shape in `generated_decorators_census_D09`.

    The wrapper's own source is re-read on every collection: it must call the function it wraps exactly once
    per path, read/lock/refuse before that call, and write nothing itself (listed hooks only after it). The
    wrapped function stays the owner the compiler walks; any other shape refuses with its own fact.
    """
    where = f"{code.co_filename}:{code.co_firstlineno}"
    refusal = f"{where}: application decorator needs its own effect projection"
    qualname = getattr(code, "co_qualname", "")
    top, _, rest = qualname.partition(".<locals>.")
    module = _module_of(code, function)
    if not rest or module is None:
        raise SourceGap(refusal)
    try:
        outer = tree(inspect.unwrap(reduce(getattr, top.split("."), module)))
    except (AttributeError, SourceGap, StopIteration) as error:
        raise SourceGap(f"{refusal}: the decorator factory {top} is not inspectable") from error
    shape = derive(outer, rest.rsplit(".<locals>.", 1)[-1])
    if isinstance(shape, str):
        raise SourceGap(f"{refusal}: {shape}")
    return shape


def implementation(function):
    """D11's unwrap, with the reviewed decorator projections above; unreviewed application wrappers refuse."""
    current = function
    while hasattr(current, "__wrapped__"):
        code = getattr(current, "__code__", None)
        if code is not None and "apps" in Path(code.co_filename).parts:
            project_decorator(code, current)
        current = current.__wrapped__
    return inspect.unwrap(current)


# --- 3. constants resolved from the registry ---------------------------------------------------------
def literal(site, node, namespace):
    """D11's literal, plus an f-string whose every hole is a bound plain string/int parameter."""
    if not isinstance(node, ast.JoinedStr):
        return shared_literal(site, node, namespace)
    parts, scope = [], getattr(site.function, "__globals__", {})
    for part in node.values:
        if isinstance(part, ast.Constant) and isinstance(part.value, str):
            parts.append(part.value)
            continue
        hole = part.value if isinstance(part, ast.FormattedValue) and part.conversion == -1 \
            and part.format_spec is None else None
        value = namespace.get(hole.id) if isinstance(hole, ast.Name) else None
        # A parameter that is also a module global may have resolved to the global, not the caller's value.
        shadowed = isinstance(hole, ast.Name) and hole.id in scope and hole.id in inspect.signature(
            site.function).parameters and scope[hole.id] is value
        if isinstance(value, bool) or not isinstance(value, (str, int)) or shadowed:
            site.missing(f"literal/registry constant required for {ast.unparse(node)}")
        parts.append(str(value))
    return "".join(parts)  # the registry membership of the result is still checked by authority()


# --- 4. lifecycle models born in their default state ---------------------------------------------------
STATE_NAMES = {"state", "status"}
BORN_IN_DEFAULT = {
    "makerspaces.MakerspaceMembership": "membership rows start in the model default status; transitions belong to "
                                       "the staff-account/membership lifecycle services, not to these creators",
    "boxes.QrCode": "QR rows start in the model default status; revoke/reassign live in the QR workflow",
}


def lifecycle_born_in_default(model, calls):
    """True when no function in the walked graph writes the state/status field, so a created row keeps its default."""
    if model._meta.label not in BORN_IN_DEFAULT:
        return False
    fields = [field for field in model._meta.concrete_fields if field.name in STATE_NAMES and field.choices]
    if not all(field.has_default() for field in fields):
        return False
    for function in {site.function for site, _target, _local in calls}:
        for site in sites(function):
            node = site.node
            targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(
                node, (ast.AugAssign, ast.AnnAssign)) else []
            if any(isinstance(part, ast.Attribute) and part.attr in STATE_NAMES
                   for target in targets for part in ast.walk(target)):
                return False
            if isinstance(node, ast.Call) and any(item.arg in STATE_NAMES or item.arg is None
                                                  for item in node.keywords):
                return False
    return True


# --- 5. custom root decoders with a reviewed HTTP grammar -------------------------------------------------
class _Reference:
    def to_internal_value(self, data):
        if not isinstance(data, Mapping):
            refuse_body(self, gettext("Expected an object."))
        unknown = set(data) - {name for name, field in self.fields.items() if not field.read_only}
        if unknown:
            raise serializers.ValidationError({name: "Unexpected field." for name in sorted(unknown)})
        return super().to_internal_value(data)


from collections.abc import Mapping  # noqa: E402  (names the reference body resolves, never executed)
from django.utils.translation import gettext  # noqa: E402
from rest_framework import serializers  # noqa: E402
from apps.core.closed_input import refuse_body  # noqa: E402


def root_decoder(schema):
    """None for DRF's own root decoder, "strict" for the reviewed strict-mapping decoder, else a SourceGap.

    Strict grammar: a non-mapping root is `non_field_errors: [invalid]` (`refuse_body` files the text there on a
    top-level serializer; inside a parent the parent files it under the field's name); every key that is not a writable
    field (unknown OR read-only) is refused as `{key: [invalid]}`; otherwise DRF's own decoding runs.
    """
    decoder = inspect.unwrap(schema.to_internal_value)
    if decoder is serializers.Serializer.to_internal_value:
        return None
    try:
        same = ast.dump(tree(decoder)) == ast.dump(tree(_Reference.to_internal_value))
    except SourceGap:
        same = False
    if not same:
        raise SourceGap(f"{schema.__module__}.{schema.__name__}: custom root decoder needs its exact HTTP grammar")
    return "strict"


# --- 6. negative feature predicates through a reviewed `and` wrapper --------------------------------------------
def feature_wrapper(function, feature_enabled):
    """(parameter names, gate expression) when `function` is one `return <and-chain>` holding exactly one
    `feature_enabled(<param>, <gate>)` conjunct: a truthy result then PROVES that gate is on, so `not function(...)`
    refuses every request whose gate is off (the module conjunct only adds further refusals)."""
    try:
        parsed = tree(function)
    except (SourceGap, StopIteration):
        return None
    body = [node for node in parsed.body if not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant))]
    if len(body) != 1 or not isinstance(body[0], ast.Return) or not isinstance(body[0].value, ast.BoolOp) \
            or not isinstance(body[0].value.op, ast.And):
        return None
    scope = getattr(function, "__globals__", {})
    hits = [part for part in body[0].value.values if isinstance(part, ast.Call) and len(part.args) >= 2
            and isinstance(part.func, ast.Name) and scope.get(part.func.id) is feature_enabled]
    return ([item.arg for item in parsed.args.args], hits[0].args[1]) if len(hits) == 1 else None


def negative_feature(site, predicate, local, feature_enabled, reference):
    """(shape is reviewed, resolved gate or None) for the `not <call>` predicate guarding a feature_off refusal."""
    if not (isinstance(predicate, ast.UnaryOp) and isinstance(predicate.op, ast.Not)
            and isinstance(predicate.operand, ast.Call)):
        return False, None
    call = predicate.operand
    target = reference(call.func, local)
    if target is feature_enabled:
        return True, (literal(site, call.args[1], local) if len(call.args) >= 2 else None)
    found = feature_wrapper(target, feature_enabled) if inspect.isfunction(target) else None
    if found is None:
        return False, None
    names, gate = found
    scope = dict(target.__globals__)
    for name in names:
        scope.pop(name, None)  # a parameter never falls back to a same-named module global
    for name, argument in zip(names, call.args):
        try:
            scope[name] = literal(site, argument, local)
        except SourceGap:
            pass  # a non-literal argument (the makerspace) is only fatal if the gate expression needs it
    try:
        return True, literal(site, gate, scope)
    except SourceGap:
        return True, None
