"""Reviewed source policies and implicit private reads, independently of key calls."""
import ast

from tests.events.preparation_inventory_r16 import EVENTS, dotted
from tests.events.preparation_inventory_r16 import PRIVATE_FIELDS


def tree(relative, extra=None):
    return ast.parse((extra or {}).get(relative, (EVENTS / relative).read_text(encoding="utf-8-sig")))


def function(relative, name, extra=None):
    return next(node for node in ast.walk(tree(relative, extra))
                if isinstance(node, ast.FunctionDef) and node.name == name)


def calls(node, name):
    return [child for child in ast.walk(node) if isinstance(child, ast.Call) and dotted(child.func) == name]


def station_source(view_name, target_call, extra):
    view = next(node for node in tree("views_checkin_station.py", extra).body
                if isinstance(node, ast.ClassDef) and node.name == view_name)
    policies = [node for node in ast.walk(view) if isinstance(node, ast.FunctionDef) and node.name == "source_revalidate"]
    return (len(policies) == 1 and bool(calls(policies[0], "self.station_session"))
            and all(part in ast.unparse(policies[0]) for part in (
                "current.pk != fresh.pk", "session != session_id", "(live.pk, live.version) != (credential.pk, credential.version)"))
            and any(any(kw.arg == "source_revalidate" and ast.unparse(kw.value) == "source_revalidate"
                        for kw in call.keywords) for call in calls(view, target_call)))


def source_policy_failures(module, name, extra=None):
    relative = module + ".py"
    preflight = function("services_preflight.py", "preflight", extra)
    node = function(relative, name, extra)
    failures = []

    def need(ok, reason):
        if not ok:
            failures.append((relative, name, reason))

    branches = [child for child in ast.walk(preflight) if isinstance(child, ast.If)
                and ast.unparse(child.test) == "module == '" + module + "'"]
    if module in {"services_checkin", "services_checkin_roster"}:
        policy_name = "attendance_admission" if module == "services_checkin" else "roster_admission"
        policies = [call for branch in branches for call in calls(branch, policy_name)]
        expected = {"actor", "session_id", "station_version", "lease", "source", "source_revalidate"} if module == "services_checkin" else {
            "actor", "kind", "session_id", "station_version", "source_revalidate"}
        expected_values = {key: "values.get('" + key + "')" for key in expected}
        expected_values["actor"] = "actor"
        if module == "services_checkin":
            expected_values["source"] = "values.get('source', 'online')"
        else:
            expected_values["kind"] = "values['kind']"
        need(len(policies) == 1 and {kw.arg: ast.unparse(kw.value) for kw in policies[0].keywords} == expected_values,
             "missing addressed source admission")
        policy = function(relative, policy_name, extra)
        required = {"credential_for_event", "fresh_actor"}
        if module == "services_checkin":
            required |= {"offline_receipt_admission", "require", "source_revalidate"}
            writer = function(relative, "mark_attended_locked", extra)
            need(any(any(kw.arg == "lease" and ast.unparse(kw.value) == "lease" for kw in call.keywords)
                     for call in calls(writer, policy_name)), "missing locked source admission")
            need(any(any(kw.arg == "lease" and ast.unparse(kw.value) == "lease" for kw in call.keywords)
                     for call in calls(node, "mark_attended_locked")), "missing locked lease forwarding")
            process = function("services_checkin_sync.py", "_process", extra)
            need(any(any(kw.arg == "lease" and ast.unparse(kw.value) == "lease" for kw in call.keywords)
                     for call in calls(process, "mark_attended_with_event")), "missing verified sync lease")
            need(station_source("EventStationSyncView", "synchronize", extra), "missing authenticated sync source")
            offline = function("badge_prints.py", "offline_receipt_admission", extra)
            need(all(calls(offline, key) for key in ("sync_is_open", "event_authority.require", "credential_for_event")),
                 "incomplete lease policy")
        else:
            required |= {"event_authority.require", "require_feature", "source_revalidate"}
            need(bool(calls(node, policy_name)), "missing locked source admission")
            need(station_source("EventStationRosterView", "issue_roster", extra), "missing authenticated roster source")
        need(required <= {dotted(call.func) for call in ast.walk(policy) if isinstance(call, ast.Call)},
             "incomplete addressed source policy")
        need("credential.version != station_version" in ast.unparse(policy), "missing current station version")
    elif module == "orders_claims":
        need(any(calls(branch, "require_claim_standing") for branch in branches), "missing claim bearer standing")
        need(all(calls(node, key) for key in ("require_claim_standing", "require_registration_access", "require_claimant")),
             "incomplete locked claimant policy")
        need(any(calls(branch, "require_feature") and calls(branch, "require_registration_access")
                 for branch in branches), "incomplete preparing claimant policy")
        standing = function(relative, "require_claim_standing", extra)
        need(bool(calls(standing, "secrets.compare_digest")) and "seat.order.buyer_id == user.pk" in ast.unparse(standing),
             "incomplete bearer or buyer binding")
    elif name == "_accept":
        need(all(calls(node, key) for key in ("require_transfers", "require_registration_access", "require_recipient")),
             "incomplete locked transfer policy")
        need("transfer.token_digest != transfer_token_digest" in ast.unparse(node), "missing transfer bearer binding")
        need(bool(calls(preflight, "require_transfers")) and any(calls(branch, "get_object_or_404")
                 and calls(branch, "module_enabled") for branch in branches), "incomplete preparing transfer policy")
    return failures


def private_read_failures(extra=None):
    """A moved attribute read is a private operation even with no explicit prepare()."""
    failures = []
    # These are metadata-only entrypoints. Recipient reads belong inside the
    # admitted locked command; a helper call is just as private as an attribute.
    entrypoints = {"services_preflight.py": ("preflight",),
                   "orders_claims.py": ("find_claim", "open_claim", "claim", "claim_own_seat"),
                   "transfers.py": ("find_offer", "open_offer", "accept")}
    for relative, names in entrypoints.items():
        for name in names:
            node = function(relative, name, extra)
            for child in ast.walk(node):
                private = isinstance(child, ast.Attribute) and isinstance(child.ctx, ast.Load) and child.attr in PRIVATE_FIELDS
                projection = isinstance(child, ast.Call) and dotted(child.func).split(".")[-1] in {
                    "require_recipient", "require_claimant", "minimum_roster", "rows", "decrypt_source",
                    "get_dek", "decrypt_with_key_loader", "prepared_key", "unwrap_dek"}
                if private or projection:
                    failures.append((relative, name, child.lineno, "private read before complete admission"))
    for relative, name, gates, projections, fields in (
        ("orders_claims.py", "_claim", ("require_feature", "require_registration_access", "require_claim_standing"),
         {"require_claimant", "fill_seat"}, {"attendee_email"}),
        ("transfers.py", "_accept", ("require_transfers", "require_registration_access"),
         {"require_recipient", "_move"}, {"to_email"}),
        ("services_checkin_roster.py", "issue_roster", ("roster_admission",),
         {"minimum_roster", "rows", "current_checkin_payload"}, {"name", "email", "phone", "printed_name"}),
        ("contributions/role_workflow.py", "edit", ("admit_capabilities",), set(), PRIVATE_FIELDS),
    ):
        node = function(relative, name, extra)
        positions = [call.lineno for gate in gates for call in calls(node, gate)]
        private = [child for child in ast.walk(node) if (
            isinstance(child, ast.Attribute) and isinstance(child.ctx, ast.Load) and child.attr in fields
            or isinstance(child, ast.Call) and dotted(child.func).split(".")[-1] in projections)]
        if len(positions) < len(gates) or any(child.lineno <= max(positions, default=node.end_lineno) for child in private):
            failures.append((relative, name, "private read before complete admission"))
    for view_name, field in (("TicketClaimView", "attendee_email"), ("TicketTransferAcceptView", "to_email")):
        relative = "views_ticketing_claims.py"
        view = next(node for node in tree(relative, extra).body if isinstance(node, ast.ClassDef) and node.name == view_name)
        handler = next(node for node in view.body if isinstance(node, ast.FunctionDef) and node.name == "get")
        guarded = {id(child) for block in ast.walk(handler) if isinstance(block, ast.With)
                   and any(isinstance(item.context_expr, ast.Call) and dotted(item.context_expr.func) == "read_boundary"
                           for item in block.items) for child in ast.walk(block)}
        reads = [node for node in ast.walk(handler) if isinstance(node, ast.Attribute)
                 and isinstance(node.ctx, ast.Load) and node.attr == field]
        if not reads or any(id(node) not in guarded for node in reads):
            failures.append((relative, view_name, "private preview read outside admission"))
    for name, delegate in (("assign_attendees", "_assign_attendees"), ("chase", "_chase")):
        relative = "orders_attendees.py"
        node = function(relative, name, extra)
        guarded = {id(child) for block in ast.walk(node) if isinstance(block, ast.With)
                   and any(isinstance(item.context_expr, ast.Call) and dotted(item.context_expr.func) == "_buyer_boundary"
                           for item in block.items) for child in ast.walk(block)}
        delegates = calls(node, delegate)
        if not delegates or any(id(call) not in guarded for call in delegates):
            failures.append((relative, name, "attendee command outside admission"))
    return failures
