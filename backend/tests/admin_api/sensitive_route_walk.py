"""Staff handlers that return money, personal details or a stored file, and the checks each one reaches.

Built on `member_scope_walk` (static, no database). Both halves are read from what the handler references, so
they over-report rather than miss: a listed handler may only mention a word, and a reached check may guard
one branch only. The decision table records the reached checks, so a removed check or a new handler fails.
"""
import ast
import importlib
import re
from functools import lru_cache

from django.urls import get_resolver

from tests.admin_api import member_scope_walk as walk

KINDS = {
    "money": re.compile(r"amount|balance|payment|refund|payout|revenue|outstanding|price|_fee\b|budget|invoice|"
                        r"receipt|settlement|ledger|\bcharge", re.IGNORECASE),
    "person": re.compile(r"email|phone|requester|member_name|display_name|username|holder|borrower|answers|"
                         r"date_of_birth|full_name|\b(registration|signup|attendee|applicant|guest|visitor)(\.|__)name\b|"
                         r"model = (EventRegistration|Visitor|GuestAccess)\b[\s\S]{0,400}?'name'"),
    "file": re.compile(r"download|presign|object_key|artifact|csv_response|xlsx|export_response|"
                       r"StreamingHttpResponse|FileResponse|signed_url"),
}
# A check is "reached" only when the walk arrives in one of these exact functions; importing or using something
# else from the same module does not count. Whether it is reached with this row's data cannot be read statically:
# that is what a behaviour test is for (`PROVEN` in the registry test).
_UNIT = {
    "apps.makerspaces.member_unit_scope": "unit_paths_for is_narrowed narrow_by_unit_lookup narrow_memberships "
    "member_in_scope require_member_in_scope unit_in_scope require_space_wide holds_space_wide "
    "require_space_wide_any require_request_in_scope allowed_member_ids allowed_user_ids narrow_user_queryset "
    "user_in_scope require_user_in_scope",
    "apps.groupings.scope": "narrow value_in_scope",
    "apps.payments.unit_payer_scope": "payer_user_ids narrow_payments require_payer_in_scope",
    "apps.events.unit_scope": "narrow allowed_ids require require_registrations",
    "apps.events.hackathons.application_scope": "narrow_applications require_applications require_subjects",
    "apps.payments.event_payouts.unit_scope": "narrow is_limited require_owners",
    "apps.operations.report_unit_scope": "refusal_reason require_report_unit_scope",
    "apps.operations.report_member_scope": "member_ids",
    "apps.operations.report_schedule_reach": "manageable manager_reaches recipient_reaches",
    "apps.operations.ledger_visibility": "in_unit_rows visible_holder_q",
}
_WINDOW = {
    "apps.accounts.pii_presentation": "pii_visible person_space_ids person_pii_visible mask_data "
    "require_pii_access PiiMaskingSerializerMixin",
}
CHECKS = {kind: {f"{module}.{name}" for module, names in homes.items() for name in names.split()}
          for kind, homes in (("unit", _UNIT), ("window", _WINDOW))}


def _defs(module):
    try:
        return walk._module(module)[0]
    except TypeError:  # a namespace package has no file of its own
        return {}


@lru_cache(maxsize=None)
def _imports(name):
    """name -> (module, original) for one module. Relative imports count: the barrels here use them."""
    try:
        module = importlib.import_module(name)
        with open(module.__file__, encoding="utf-8") as handle:
            tree = ast.parse(handle.read())
    except (ImportError, AttributeError, OSError, TypeError):
        return {}
    package = module.__spec__.parent.split(".")
    found = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        base = package[:len(package) - node.level + 1] if node.level else []
        source = ".".join([*base, *([node.module] if node.module else [])])
        if source.startswith("apps"):
            for alias in node.names:
                found[alias.asname or alias.name] = (source, alias.name)
    return found


def _resolve(module, name, depth=0):
    if name in _defs(module):
        return module, name
    if name in _imports(module) and depth < 6:
        return _resolve(*_imports(module)[name], depth + 1)
    return None


def _targets(module, node):
    imports = _imports(module)
    for child in ast.walk(node):
        target = None
        if isinstance(child, ast.Name):
            target = _resolve(module, child.id)
        elif isinstance(child, ast.Attribute) and isinstance(child.value, ast.Name) and child.value.id in imports:
            source, original = imports[child.value.id]
            target = _resolve(f"{source}.{original}", child.attr) or _resolve(source, child.attr)
        if target:
            yield target


def _source(module, name):
    return ast.unparse(_defs(module)[name])


#: Answers only whether a space is served; the "settlement" in it is a state of the space, not money.
_NO_DATA = ("apps.makerspaces.servability", "is_servable")


def _nearby(parts):
    """The handler's own source and what it references directly (its serializers and services)."""
    words = [ast.unparse(node) for _, node in parts]
    for module, name in {target for module, node in parts for target in _targets(module, node)}:
        if not walk._SKIP.search(module) and (module, name) != _NO_DATA:
            words.append(_source(module, name))
    return "\n".join(words)


def reached_by(parts):
    """Dotted names of every definition the whole walk from this handler arrives in."""
    queue = [target for module, node in parts for target in _targets(module, node)]
    seen = set()
    while queue:
        module, name = item = queue.pop()
        if item in seen or item in walk.DISPLAY:  # a payload that only says what is closed protects nothing
            continue
        seen.add(item)
        if not walk._SKIP.search(module):
            queue.extend(_targets(module, _defs(module)[name]))
    # A check handler that is itself one of the handler's parts (a mixin on the view) counts too.
    own = {f"{module}.{node.name}" for module, node in parts if getattr(node, "name", None)}
    return own | {f"{module}.{name}" for module, name in seen}


# Handlers whose kind the words cannot show: a person's plain `name`, or a link that opens the data elsewhere.
BY_HAND = {
    "analytics.api.AnalyticsEmbedView.get": "money",  # the dashboard behind the link may chart the ledger
    "events.judging.views_prize.PrizeClaimReveal.post": "person",  # the payee details of one winner
    "events.id_cards_views.EventCardScanView.post": "person",
    "events.views_checkin_station_admin.EventStationRevealView.post": "person",
    "events.views_checkin_station_admin.EventStationRotateView.post": "person",
    "events.id_cards_views_settings.EventCardExtrasView.get": "person",
    "events.views_badge_prints.EventBadgeDeskView.get": "person",
    "events.views_checkin_offline.EventOfflineRosterView.get": "person",
}


def decision_of(parts, extra=()):
    """"money,person | unit,window" for a sensitive handler, "permission" standing for neither; else None."""
    words = _nearby(parts)
    kinds = [kind for kind, pattern in KINDS.items() if pattern.search(words) or kind in extra]
    if not kinds:
        return None
    reached = reached_by(parts)
    checks = [check for check, functions in CHECKS.items() if reached & functions]
    return f"{','.join(kinds)} | {','.join(checks) or 'permission'}"


@lru_cache(maxsize=1)
def sensitive_handlers():
    """{handler key: decision string} over every staff handler a unit-limited or unwindowed person can call."""
    found = {}
    for view in set(walk._views(get_resolver())):
        if walk._superadmin_only(view):
            continue
        for key, parts, *hooks in walk._handlers(view):
            decision = decision_of([*parts, *(part for group in hooks for part in group)],
                                   (BY_HAND[key],) if key in BY_HAND else ())
            if decision:
                found[key] = decision
    return found
