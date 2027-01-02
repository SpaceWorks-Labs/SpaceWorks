"""Inspect decorated source policies instead of assuming every preflight is complete."""
import ast

from tests.events.preparation_inventory_r16 import EVENTS, dotted

# Default-false decorators need a reviewed source policy in addition to the
# command table. Permission decorators carry their literal into shared preflight.
CUSTOM = {
    "attendance_confirmation": {"reply"}, "badge_prints": {"record_receipts"},
    "contributions.crew_workflow": {"signup", "end"},
    "orders_cancel": {"_cancel_event", "_cancel_series", "_cancel_seats_for_refund", "_cancel_one_for_refund"},
    "orders_checkout": {"place_order"}, "orders_claims": {"_claim"}, "orders_refunds": {"run"},
    # Reviewed: `_note` writes one reason on a seat whose claim standing `_claim` already proved, and `_retry` is
    # the sweep acting for the buyer who paid; `_keep_reason` and `_confirm_waiting` are the same sweep acting as the
    # system (no caller can name them). All four re-read the locked seat and paid order.
    "orders_seating": {"_note", "_retry", "_keep_reason", "_confirm_waiting"},
    "orders_type_change": {"change_type"}, "passes": {"place_pass_order"}, "pay_window": {"_expire"},
    "reminders_payments": {"_expire_event", "_expire_series"},
    "services_checkin": {"mark_attended_with_event"}, "services_checkin_roster": {"issue_roster"},
    "services_event_details": {"update_event"},
    "services_registration": {"register"}, "services_registration_state": {"cancel_registration"},
    # Reviewed: the preflight branch for this module proves the registration belongs to the caller.
    "services_registration_own": {"edit_own_registration_answers"}, "services_series_update": {"update_series"},
    # Reviewed: the ticket edit keeps its own module and feature gate inside (`_locked_ticket`), and the
    # view already scoped the caller to the ticket's event; the boundary adds only fences and credential prep.
    "ticketing_edit": {"_update_ticket"}, "transfers": {"offer_transfer_once", "_accept", "cancel_transfer"},
}


def decorated_source_failures(relative, function, extra_sources=None):
    def tree(path):
        text = (extra_sources or {}).get(path)
        return ast.parse(text if text is not None else (EVENTS / path).read_text(encoding="utf-8-sig"))
    module = relative.removesuffix(".py").replace("/", ".")
    node = next(node for node in ast.walk(tree(relative)) if isinstance(node, ast.FunctionDef) and node.name == function)
    decorator = next(item for item in node.decorator_list
                     if dotted(item.func if isinstance(item, ast.Call) else item).endswith("event_write"))
    keywords = {item.arg: item.value for item in decorator.keywords} if isinstance(decorator, ast.Call) else {}
    if ast.literal_eval(keywords.get("paid_settlement", ast.Constant(False))):
        return []  # The paid-ledger declaration has its separate verified admission.
    if ast.literal_eval(keywords.get("permission", ast.Constant(False))) is not False:
        return []  # The actual literal is forwarded twice by event_write.
    preflight = tree("services_preflight.py")
    permissions = ast.literal_eval(next(node.value for node in preflight.body if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "PERMISSIONS" for target in node.targets)))
    if module not in permissions and function not in CUSTOM.get(module, set()):
        return [(relative, function, "unreviewed decorated source policy")]
    if module in {"services_checkin", "services_checkin_roster", "orders_claims", "transfers"}:
        from tests.events.admission_policies_r37_cx11a import source_policy_failures
        return source_policy_failures(module, function, extra_sources)
    if module != "badge_prints":
        return []
    branches = [child for child in ast.walk(preflight) if isinstance(child, ast.If)
                and ast.unparse(child.test) == "module == 'badge_prints'"]
    calls = [call for branch in branches for call in ast.walk(branch) if isinstance(call, ast.Call)
             and dotted(call.func) == "receipt_admission"]
    if len(calls) != 1 or {item.arg: ast.unparse(item.value) for item in calls[0].keywords} != {
            "actor": "actor", "method": "values.get('method')", "source_revalidate": "values.get('source_revalidate')"}:
        return [(relative, function, "missing receipt source admission")]
    policy = next(child for child in ast.walk(tree(relative))
                  if isinstance(child, ast.FunctionDef) and child.name == "receipt_admission")
    required = {"fresh_actor", "event_authority.require", "source_revalidate", "require_feature", "require_desk_print"}
    if not required <= {dotted(call.func) for call in ast.walk(policy) if isinstance(call, ast.Call)}:
        return [(relative, function, "incomplete receipt source policy")]
    return []


def implicit_print_admission_failures(extra_sources=None):
    relative = "certificates/print_boundary.py"
    text = (extra_sources or {}).get(relative, (EVENTS / relative).read_text(encoding="utf-8-sig"))
    tree = ast.parse(text)
    node = next(child for child in tree.body if isinstance(child, ast.FunctionDef) and child.name == "print_command")
    admissions = [child.value for child in node.body if isinstance(child, ast.Expr) and isinstance(child.value, ast.Call)
                  and dotted(child.value.func) == "admit_capabilities"]
    prepares = [child for child in ast.walk(node) if isinstance(child, ast.Call) and dotted(child.func) == "prepare_scope"]
    if len(admissions) != 1 or not prepares or any(call.lineno <= admissions[0].lineno for call in prepares):
        return [(relative, "print_command", "missing admission before implicit recipient preparation")]
    from tests.events.admission_policies_r37_cx11a import private_read_failures
    return private_read_failures(extra_sources)
