
"""Keep SQL row locks on makerspaces and domain parents in the shared lock module."""

import ast
import re
from collections import defaultdict
from pathlib import Path

from tests.lock_order_register import unregistered


APPS = Path(__file__).resolve().parents[1] / "apps"
CENTRAL = "core/lock_order.py"
# Keep in step with level 3 in core/lock_order.py.
PROTECTED_MODELS = frozenset({
    "Makerspace",
    "Event", "EventSeries", "BookableSpace", "CardDesign",
    "ChannelConfiguration", "NotificationCredentialVersion", "MessagingSenderIdentity",
    "MessagingSenderCredential", "MakerspaceMessagingSettings", "ReminderRoutingSettings",
    "NotificationTimingPolicy", "ChatTemplate", "EmailTemplate", "MachineTypeEmailTemplate",
    "WhatsAppTemplate", "WhatsAppTemplateBinding", "CloudEmailBudgetAccount",
    "OrganizationEmailSender", "PlatformEmailSettings", "PlatformPushSettings",
    "PlatformSmsSettings", "PlatformWhatsAppSettings", "PlatformAttestationSettings",
})
# Historical data migrations use the schema editor and the historical app registry.
ALLOWLIST = {
    ("accounts/migrations/_0050_conversion.py", "convert_account", "Makerspace"):
        "Historical account unification uses the schema editor's connection and historical manager.",
    ("makerspaces/migrations/0046_retire_print_manager.py", "migrate_print_manager_memberships", "Makerspace"):
        "Historical role removal predates the scoped PII fence and runs inside Django's migration transaction.",
    ("encryption/migrations/0004_pii_write_fence.py", "<module>", "Event"):
        "The historical database trigger stabilizes the event that supplies the registration's PII tenant.",
    ("encryption/migrations/0004_pii_write_fence.py", "<module>", "BookableSpace"):
        "The historical database trigger stabilizes the booking's space while resolving its PII tenant.",
    ("events/migrations/0032_website_constraints.py", "<module>", "Event"):
        "The historical website interval trigger serializes concurrent changes to occurrence windows.",
    ("events/migrations/0032_website_constraints.py", "<module>", "EventSeries"):
        "The historical website interval trigger serializes concurrent changes to series windows.",
    ("events/migrations/0033_website_owner_windows.py", "<module>", "EventSeries"):
        "The historical website owner trigger reads series bounds under a share lock.",
    ("events/migrations/0039_website_snapshot_guards.py", "<module>", "Event"):
        "The replacement database trigger stabilizes occurrence windows before validating website snapshots.",
    ("events/migrations/0039_website_snapshot_guards.py", "<module>", "EventSeries"):
        "The replacement database trigger stabilizes series windows before validating website snapshots.",
}
RELATIONS = {
    "makerspace": "Makerspace", "target_makerspace": "Makerspace", "source_makerspace": "Makerspace",
    "created_makerspace": "Makerspace", "destination_makerspace": "Makerspace", "inviter_makerspace": "Makerspace",
    "payment_via_makerspace": "Makerspace", "registered_via_makerspace": "Makerspace",
    "source_tenant": "Makerspace", "staff_makerspace": "Makerspace", "storage_makerspace": "Makerspace",
    "via_makerspace": "Makerspace", "event": "Event", "pickup_event": "Event", "source_event": "Event",
    "series": "EventSeries", "bookable_space": "BookableSpace", "room": "BookableSpace", "space": "BookableSpace",
    "configuration": "ChannelConfiguration", "design": "CardDesign", "identity": "MessagingSenderIdentity",
    "account": "CloudEmailBudgetAccount",
}
REVERSE_MANAGERS = {
    "bookable_spaces": "BookableSpace", "card_designs": "CardDesign",
    "events": "Event", "event_series": "EventSeries", "occurrences": "Event",
    "chat_templates": "ChatTemplate", "email_templates": "EmailTemplate",
    "machine_type_email_templates": "MachineTypeEmailTemplate",
    "channelconfiguration_set": "ChannelConfiguration", "credential_versions": "NotificationCredentialVersion",
    "messagingsenderidentity_set": "MessagingSenderIdentity", "whatsapptemplatebinding_set": "WhatsAppTemplateBinding",
    "created_makerspaces": "Makerspace",
}
TABLE_MODELS = {
    f"{app}_{model.lower()}": model
    for app, models in {
        "accounts": {"PlatformAttestationSettings"},
        "bookings": {"BookableSpace"},
        "card_designs": {"CardDesign"},
        "events": {"Event", "EventSeries"},
        "makerspaces": {"Makerspace"},
        "operations": {"CloudEmailBudgetAccount"},
    }.items()
    for model in models
}
TABLE_MODELS.update({f"integrations_{model.lower()}": model for model in PROTECTED_MODELS - set(TABLE_MODELS.values())})
SQL_LOCK = re.compile(r"\bFOR\s+(?:NO\s+KEY\s+UPDATE|UPDATE|KEY\s+SHARE|SHARE)\b", re.I)
SQL_NAME = r'"?[a-z_][a-z_0-9]*"?'
SQL_TABLE = re.compile(rf"\b(?:FROM|JOIN)\s+(?:{SQL_NAME}\s*\.\s*)?({SQL_NAME})"
                       rf"(?:\s+(?:AS\s+)?((?!(?:JOIN|LEFT|RIGHT|INNER|FULL|CROSS|OUTER|ON|"
                       rf"WHERE|ORDER|LIMIT|FOR|GROUP|HAVING|RETURNING)\b){SQL_NAME}))?", re.I)
MODEL_TABLES = {model: table for table, model in TABLE_MODELS.items()}
MANAGERS = {"objects", "_base_manager", "_default_manager", "all_objects", "all_tracks"}
SQL_TARGETS = re.compile(rf"\s+OF\s+({SQL_NAME}(?:\s*,\s*{SQL_NAME})*)", re.I)
QUERY_FACTORIES = {"servable_queryset": "Makerspace", "visible_spaces": "Makerspace"}


def _tail(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


def _literal(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else ""


def _lexical_scopes(tree, models=PROTECTED_MODELS):
    """Index assignments in their lexical scopes and collect enclosing AST nodes."""
    parents, owners, bindings, returns = {}, {}, defaultdict(lambda: defaultdict(list)), defaultdict(list)

    def visit(node, scope):
        owners[node] = scope
        if isinstance(node, ast.ClassDef):
            scope = node
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            bindings[scope][node.name].append(node)
            for arg in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs):
                if arg.annotation is not None:
                    bindings[node][arg.arg].append(arg.annotation)
            scope = node
        if isinstance(node, ast.ImportFrom):
            for item in node.names:
                if item.name in models:
                    bindings[scope][item.asname or item.name].append(ast.Name(id=item.name))
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.NamedExpr)):
            targets = node.targets if isinstance(node, ast.Assign) else (node.target,)
            for target in targets:
                if isinstance(target, ast.Name) and node.value is not None:
                    bindings[scope][target.id].append(node.value)
        if isinstance(node, ast.For) and isinstance(node.target, ast.Name):
            sources = node.iter.elts if isinstance(node.iter, (ast.Tuple, ast.List)) else [node.iter]
            bindings[scope][node.target.id].extend(sources)
        if isinstance(node, ast.Return) and node.value is not None:
            returns[scope].append(node.value)
        for child in ast.iter_child_nodes(node):
            parents[child] = node
            visit(child, scope)

    visit(tree, tree)
    return parents, owners, bindings, returns, models


def _query_models(node, scope, index, seen=frozenset()):
    """Trace queryset receivers through manager chains and local aliases."""
    _, owners, bindings, returns, models = index
    if node in seen:
        return set()
    seen = seen | {node}
    direct = _tail(node)
    if direct in models:
        return {direct}
    if isinstance(node, ast.Constant) and _literal(node) in models:
        return {_literal(node)}
    if isinstance(node, ast.Name):
        local = scope
        while local is not None and node.id not in bindings[local]:
            local = owners.get(local) if local in owners and owners[local] is not local else None
        return {model for value in bindings[local].get(node.id, ())
                for model in _query_models(value, local, index, seen)}
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return {model for value in returns[node] for model in _query_models(value, node, index, seen)}
    if isinstance(node, ast.Subscript):
        model = _literal(node.slice).rsplit(".", 1)[-1]
        return {model} if model in models else set()
    if isinstance(node, ast.IfExp):
        return _query_models(node.body, scope, index, seen) | _query_models(node.orelse, scope, index, seen)
    if isinstance(node, ast.Attribute):
        if isinstance(node.value, ast.Name) and node.value.id in {"self", "cls"}:
            return _query_models(ast.Name(id=node.attr), scope, index, seen)
        if node.attr in REVERSE_MANAGERS:
            if node.attr == "email_templates" and _tail(node.value) == "machine_type":
                return {"MachineTypeEmailTemplate"}
            return {REVERSE_MANAGERS[node.attr]}
        related = {"templates": ("ChannelConfiguration", "WhatsAppTemplate"),
                   "credentials": ("MessagingSenderIdentity", "MessagingSenderCredential")}.get(node.attr)
        if related and related[0] in _query_models(node.value, scope, index, seen):
            return {related[1]}
        relation = RELATIONS.get(node.attr)
        if node.attr == "space":
            return {"Makerspace", "BookableSpace"}
        if relation:
            return {relation}
        if node.attr in MANAGERS:
            return _query_models(node.value, scope, index, seen)
        return set()
    if isinstance(node, ast.Call):
        name = _tail(node.func)
        if name in QUERY_FACTORIES:
            if name == "servable_queryset" and node.args:
                return _query_models(node.args[0], scope, index, seen)
            return {QUERY_FACTORIES[name]}
        if name in {"get_model", "_objects"}:
            return {value for arg in node.args
                    if (value := _literal(arg).rsplit(".", 1)[-1]) in models}
        if name == "type" and node.args and _tail(node.args[0]) == "makerspace":
            return {"Makerspace"}
        if isinstance(node.func, ast.Attribute) and name != "scope_by_action":
            receiver = _query_models(node.func.value, scope, index, seen)
        else:
            receiver = _query_models(node.func, scope, index, seen)
        if name == "scope_by_action" and len(node.args) >= 3:
            return receiver | _query_models(node.args[2], scope, index, seen)
        if name.startswith("scope_") and node.args:
            return receiver | _query_models(node.args[0], scope, index, seen)
        if name in {"every_row", "type", "lock_audited_rows", "lock_related_makerspaces", "list", "sorted"} and node.args:
            return receiver | _query_models(node.args[0], scope, index, seen)
        return receiver
    return set()


def _query_chains(node, scope, index, seen=frozenset()):
    """Follow local queryset factories and aliases, keeping alternate chains separate."""
    _, owners, bindings, returns, _ = index
    if node in seen:
        return
    seen = seen | {node}
    if isinstance(node, ast.Call):
        receiver = node.func.value if isinstance(node.func, ast.Attribute) else node.func
        for chain in _query_chains(receiver, scope, index, seen):
            yield [*chain, node]
    elif isinstance(node, ast.Name):
        while scope is not None and node.id not in bindings[scope]:
            owner = owners.get(scope)
            scope = owner if owner is not scope else None
        if scope is None:
            yield []
        else:
            for value in bindings[scope][node.id]:
                if getattr(value, "lineno", 0) <= node.lineno:
                    yield from _query_chains(value, scope, index, seen)
    elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        for value in returns[node]:
            yield from _query_chains(value, node, index, seen)
    elif isinstance(node, ast.IfExp):
        yield from _query_chains(node.body, scope, index, seen)
        yield from _query_chains(node.orelse, scope, index, seen)
    else:
        yield []


def _joined_parent_models(call, index):
    parents, owners, _, _, _ = index
    after = call
    suffix = []
    while isinstance(attr := parents.get(after), ast.Attribute):
        after = parents.get(attr)
        if not isinstance(after, ast.Call):
            break
        suffix.append(after)
    for prefix in _query_chains(call.func.value, owners[call], index):
        chain = [*prefix, *suffix]
        # This filter join survives select_related(None) and narrow projections.
        if any(_tail(node.func) == "scope_personal_notifications" for node in chain):
            yield "Makerspace"
        if any(_tail(node.func) in {"values", "values_list", "exists"} for node in chain):
            continue
        paths = []
        for node in chain:
            if _tail(node.func) == "select_related":
                if len(node.args) == 1 and isinstance(node.args[0], ast.Constant) and node.args[0].value is None:
                    paths.clear()
                else:
                    paths.extend(map(_literal, node.args))
        yield from (RELATIONS[segment] for path in paths for segment in path.split("__") if segment in RELATIONS)


def _related_models(call, index):
    of = next((kw.value for kw in call.keywords if kw.arg == "of"), None)
    if isinstance(of, (ast.Tuple, ast.List)) and of.elts:
        return {RELATIONS[field] for path in of.elts if (field := _literal(path).split("__")[-1]) in RELATIONS}
    return set(_joined_parent_models(call, index))


def _sql_models(sql):
    for statement in sql.split(";"):
        for lock in SQL_LOCK.finditer(statement):
            target_match = SQL_TARGETS.match(statement, lock.end())
            targets = ({part.strip(' "').lower() for part in target_match[1].split(",")}
                       if target_match else None)
            for table, alias in SQL_TABLE.findall(statement[:lock.start()]):
                table, alias = table.strip('"').lower(), alias.strip('"').lower()
                if table in TABLE_MODELS and (targets is None or {table, alias} & targets):
                    yield TABLE_MODELS[table]


def _sql_text(node, scope, index):
    if isinstance(node, ast.JoinedStr):
        return "".join(_sql_text(part, scope, index) for part in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _sql_text(node.left, scope, index) + _sql_text(node.right, scope, index)
    if isinstance(node, ast.FormattedValue):
        if _tail(node.value) == "db_table" and _tail(node.value.value) == "_meta":
            models = _query_models(node.value.value.value, scope, index)
            if len(models) == 1:
                return MODEL_TABLES[models.pop()]
        return _literal(node.value) or "?"
    return _literal(node)


def _ordered_helpers(call, scope, index):
    name = _tail(call.func)
    if name == "lock_domain_parent" and len(call.args) >= 2:
        return {"Makerspace"} | _query_models(call.args[1], scope, index)
    if name in {"lock_makerspace", "lock_makerspaces", "lock_makerspace_rows", "lock_related_makerspaces",
                "makerspace_write_boundary"}:
        return {"Makerspace"}
    return set()


def _raw_locks(source):
    tree = ast.parse(source)
    index = _lexical_scopes(tree)
    parents, owners, _, _, _ = index
    child_locks, ordered_locks = defaultdict(list), defaultdict(lambda: defaultdict(list))
    writes = []
    for node in ast.walk(tree):
        scope = owners[node]
        if isinstance(node, (ast.Constant, ast.JoinedStr, ast.BinOp)) and not (
            isinstance(parents.get(node), ast.JoinedStr)
            or isinstance(parents.get(node), ast.BinOp) and isinstance(parents[node].op, ast.Add)
        ):
            for model in sorted(set(_sql_models(_sql_text(node, scope, index)))):
                yield node.lineno, getattr(scope, "name", "<module>"), model
        if not isinstance(node, ast.Call):
            continue
        for model in _ordered_helpers(node, scope, index):
            ordered_locks[scope][model].append(node.lineno)
        if not isinstance(node.func, ast.Attribute):
            continue
        operation = node.func.attr
        if operation == "select_for_update":
            direct = _query_models(node.func.value, scope, index)
            if not direct:
                child_locks[scope].append(node.lineno)
            for model in sorted(direct | _related_models(node, index)):
                yield node.lineno, getattr(scope, "name", "<module>"), model
        if operation in {"update", "delete"}:
            writes.append(node)

    for node in writes:
        scope = owners[node]
        if not any(line <= node.lineno for line in child_locks[scope]):
            continue
        for model in sorted(_query_models(node.func.value, scope, index)):
            first_child_lock = min(child_locks[scope])
            if not any(line < first_child_lock for line in ordered_locks[scope][model]):
                yield node.lineno, getattr(scope, "name", "<module>"), model


def test_scoped_row_locks_are_centralized():
    unexpected, used = [], set()
    for path in sorted(APPS.rglob("*.py")):
        relative = path.relative_to(APPS).as_posix()
        if relative == CENTRAL:
            continue
        source = path.read_text(encoding="utf-8-sig")
        if "select_for_update" not in source and not SQL_LOCK.search(source):
            continue
        for line, scope, model in _raw_locks(source):
            key = relative, scope, model
            if key in ALLOWLIST and key not in used:
                used.add(key)
            else:
                unexpected.append(f"{relative}:{line}: {model}")
    assert not unexpected, "Use apps.core.lock_order for these row locks:\n" + "\n".join(unexpected)
    assert used == ALLOWLIST.keys(), f"Remove unused lock exceptions: {ALLOWLIST.keys() - used}"


def test_guard_detects_aliases_historical_models_and_joined_locks():
    source = """\
from apps.events.models import Event as Occurrence
def rows():
    return Occurrence.objects.all()
def lock_event():
    events = rows().filter(pk=1)
    return events.select_for_update()
apps.get_model("makerspaces", "Makerspace").objects.select_for_update()
Booking.objects.select_related("space__makerspace").select_for_update()
Booking.objects.select_related("space__makerspace").select_for_update(of=("self",))
bookings = Booking.objects.select_related("space__makerspace")
bookings.select_for_update()
"""
    assert sorted(_raw_locks(source)) == [
        (6, "lock_event", "Event"), (7, "<module>", "Makerspace"),
        (8, "<module>", "BookableSpace"), (8, "<module>", "Makerspace"),
        (11, "<module>", "BookableSpace"), (11, "<module>", "Makerspace"),
    ]


def test_guard_requires_explicit_targets_on_joined_parent_queries():
    source = """\
def rows():
    return Invitation.objects.select_related("source_event__payment_via_makerspace")

def locks():
    scoped = rows()
    scoped.select_for_update(no_key=True)
    scoped.select_for_update(of=("self",))
    scoped.select_related(None).select_for_update()
    scoped.select_for_update().values_list("pk", flat=True)
    InboxRow.objects.select_for_update().select_related("makerspace")
    scope_personal_notifications(user, InboxRow.objects.all()).select_for_update()
    scope_personal_notifications(user, InboxRow.objects.all()).select_related(None).select_for_update().values("pk")
"""
    assert sorted(_raw_locks(source)) == [
        (6, "locks", "Event"), (6, "locks", "Makerspace"),
        (10, "locks", "Makerspace"), (11, "locks", "Makerspace"), (12, "locks", "Makerspace"),
    ]



def test_guard_detects_raw_sql_lock_modes_and_explicit_targets():
    source = """
cursor.execute('select id from "public"."makerspaces_makerspace" for update nowait')
cursor.execute("SELECT * FROM events_event AS e FOR SHARE OF e")
cursor.execute("SELECT * FROM bookings_bookablespace FOR KEY SHARE")
cursor.execute("SELECT * FROM events_eventseries " + "FOR NO KEY UPDATE")
cursor.execute("SELECT * FROM events_event e JOIN accounts_user u ON u.id=e.created_by_id FOR UPDATE OF u")
cursor.execute("SELECT * FROM events_event")
cursor.execute("SELECT * FROM accounts_user FOR KEY SHARE")
cursor.execute("SELECT * FROM accounts_user JOIN makerspaces_makerspace ON true FOR UPDATE")
cursor.execute(f"SELECT * FROM {Makerspace._meta.db_table} FOR UPDATE")
"""
    assert sorted(_raw_locks(source)) == [
        (2, "<module>", "Makerspace"), (3, "<module>", "Event"),
        (4, "<module>", "BookableSpace"), (5, "<module>", "EventSeries"),
        (9, "<module>", "Makerspace"), (10, "<module>", "Makerspace"),
    ]


def test_guard_detects_reverse_managers_through_queryset_aliases():
    source = """
def lock_series(space: Makerspace):
    series = space.event_series.filter(pk=1)
    series.select_for_update()
    space.bookable_spaces.select_for_update()
    space.memberships.select_for_update()
    space.events.all()
"""
    assert sorted(_raw_locks(source)) == [
        (4, "lock_series", "EventSeries"), (5, "lock_series", "BookableSpace"),
    ]


def test_guard_detects_implicit_parent_locks_after_child_locks():
    source = """
def update_after_child():
    User.objects.select_for_update().get(pk=1)
    spaces = Makerspace.objects.filter(pk=2)
    spaces.update(storage_bytes_used=1)

def delete_after_child(series):
    EventRegistration.objects.filter(pk=1).select_for_update().first()
    series.occurrences.filter(pk=2).delete()

def update_without_child():
    Makerspace.objects.filter(pk=1).update(storage_bytes_used=2)

def update_after_parent(space_id):
    lock_makerspace(space_id, no_key=True)
    User.objects.select_for_update().get(pk=1)
    Makerspace.objects.filter(pk=space_id).update(storage_bytes_used=1)
    User.objects.filter(pk=1).delete()
"""
    assert sorted(_raw_locks(source)) == [
        (5, "update_after_child", "Makerspace"), (9, "delete_after_child", "Event"),
    ]

TENANT_WRITES = {"create", "bulk_create", "get_or_create", "update_or_create", "save", "update", "bulk_update"}
ORDER_NAMESPACE = "apps.core.lock_order."
TENANT_LOCKS = {
    "lock_makerspace", "lock_makerspace_rows", "lock_related_makerspaces",
    "lock_makerspaces", "lock_audited_rows", "lock_domain_parent",
    "makerspace_write_boundary",
}
# Imported lock wrappers have an explicit strength contract. Local wrappers are
# followed through their body, so they do not need an entry here.
LOCK_WRAPPERS = {
    "apps.makerspaces.guards.require_module_locked": 2,
    "apps.makerspaces.guards.require_feature_locked": 2,
    "apps.payments.donations.gates.require_fundraising_locked": 2,
    "apps.integrations.reminder_routing.lock_delivery_envelopes": 1,
    "apps.audit.verification_runs.lock_run": 1,
    "apps.audit.batches._scope_lock": 1,
    "apps.bookings.services_bookings._locked_booking": 2,
    "apps.bookings.services_bookings._locked_space": 2,
    "apps.devices.services_locks.lock_tenant": 2,
    "apps.devices.printer_access.lock_printer_tenant": 2,
    "apps.devices.printer_access.locked_device": 2,
    "apps.events.services_write_boundary.write_boundary": 3,
    "apps.events.services_core.lock_event_parent": 2,
    "apps.events.services_series_collaboration.lock_series_for_materialization": 3,
    "apps.events.services_broadcasts.locked_event": 2,
    "apps.events.services_feedback._locked_event": 3,
    "apps.events.services_core._locked_event": 3,
    "apps.hardware_requests.workflow_utils.locked_request": 3,
    "apps.organizations.services_owner.assign_owner_organization": 2,
    "apps.events.services_staff_grants._locked_target": 2,
    "apps.payments_rail.views_connect_support._lock_callback_authority": 3,
    "apps.events.credentials.boundary.event_command": 3,
    "apps.events.certificates.library.tenant_command": 2,
    "apps.event_reimbursements.transactions.command": 3,
    "apps.groupings.services.locked_space": 2,
    "apps.makerspaces.membership_features.require_membership_feature_locked": 2,
    "apps.events.hackathons.admission_transactions.command": 3,
    "apps.events.judging.boundary.mutation": 3,
    "apps.makerspaces.folded_capabilities.require_capability_locked": 2,
    "apps.makerspaces.member_units._locked": 2,
    "apps.makerspaces.lifecycle_purge.tenant_purge_scope": 3,
    "apps.makerspaces.staff_authority.lock_and_validate_staff_authority": 3,
    "apps.makerspaces.authority_lock.require_under_lock": 2,
    "apps.makerspaces.authority_lock.lock_actor_authority": 2,
    "apps.machines.service_workflow_helpers._assert_request_write_allowed": 2,
    "apps.space_controls.services_access.locked_space": 3,
    "apps.makerspaces.lifecycle.lock_space_and_card_home": 3,
    "apps.makerspaces.lifecycle_archive.lock_space_and_card_home": 3,
    "apps.presence.services._lock_account": 2,
}
# The checked result is the admission boundary. Their callers stop on a null
# result before touching a child, so only the successful path holds a lock.
RESULT_LOCK_WRAPPERS = {
    "apps.card_designs.photo_batch_apply._lock_storage_owner": 2,  # locked storage owner or skipped NOWAIT
    "apps.devices.services_adapter_webhook._lock_delivery": 3,  # only returns a delivery within its locked tenant
    "apps.procurement.auto_drafts._procurement_live": 2,  # only returns a space admitted by require_capability_locked
    "apps.integrations.broadcasts_delivery.lock_broadcast_delivery": 3,  # a delivery requires its tenant and campaign
}
# These wrappers acquire the tenant lock only on an explicitly locking call.
CONDITIONAL_LOCK_WRAPPERS = {
    "apps.accounts.staff_account_policy.scoped_space": ("lock", 2),
    "apps.devices.adapter_access.adapter_device": ("lock", 2),
}
TRANSACTION_CONTEXTS = {
    "django.db.transaction.atomic",
    "apps.tenant_migration.gate_runtime.tenant_write",
    "apps.accounts.staff_account_policy.staff_write",
    "apps.operations.reminder_services._reminder_write",
}
LOCK_CALLBACKS = {
    # These functions invoke their callback synchronously inside the event write boundary.
    "apps.events.contributions.commands.run": "mutate",
    "apps.events.judging.boundary.command": "run",
    "apps.events.programme.commands.execute_command": "execute",
}
# Concrete implementations installed by the contributor runtime.
PORT_IMPLEMENTATIONS = {
    ("apps.events.contributions.ports.ports", "grants"):
        "apps.events.contributions.grant_sources.GrantSources",
    ("apps.events.contributions.ports.ports", "admissions"):
        "apps.events.contributions.admission_adapter.CanonicalContributorAdmissions",
}
INLINE_LAMBDAS = {
    "apps.accounts.account_merge._savepoint": None,
    "apps.devices.services_printer_reports.claim_result": "validate_extra",
}
AUDITED_ENTRY_LOCKS = {
    ("event_reimbursements/purge.py", "delete"): (3,
        "The module purge plan invokes this collector only after locking the host and its event graph."),
    ("payments/reconciliation.py", "apply_reconciliation"): (1,
        "The batch acquires KEY SHARE or UPDATE, the maker-checker locks the tenant in _locked, "
        "and POS takes its tenant lock before the Payment."),
}
# These paths depend on a value correlated with a lock, beyond the lexical path facts.
AUDITED_CHILD_CONTRACTS = {
    ("accounts/services_claim.py", "consume_claim_code", "_locked_target"): ("lock_related_makerspaces",
        "Only a claim loaded by lock_related_makerspaces can reach the membership and user locks."),
    ("backup/object_restore_cleanup.py", "_clean_row", "RestoreRollbackObject.objects.select_for_update"): (
        "lock_makerspace_rows", "The locked row is filtered by makerspace_id, including NULL for deployment rows."),
    ("events/website_asset_cleanup.py", "collect_unattached", "EventPage.objects.select_for_update"): (
        "lock_domain_parent", "The occurrence and series branches both lock the same host, and a missing owner returns."),
    ("makerspaces/storage_reservations.py", "wrapped", "cover_authorization"): ("presign_reservation",
        "Both operations skip account keys. For other keys presign_reservation holds the tenant through cover_authorization."),
}
AUDITED_CALL_STRENGTHS = {
    ("card_designs/job_runner.py", "_do_chunk", "issue_from_job"): (2,
        "WALLET_ISSUE runs through _process_direct_chunk, whose serialize argument checks the same job kind."),
    ("payments/reconciliation.py", "apply_reconciliation", "issue_receipt"): (2,
        "Only a paid-offline settlement reaches receipt issue, after the full batch, maker-checker, or POS tenant lock."),
    ("integrations/notification_privacy.py", "scrub_account", "scrub_push"): (2,
        "lock_account_deliveries predeclares the inbox tenant set with the same for_pii lock before delivery locks."),
}
AUDITED_CHILD_STRENGTHS = {
    ("payments/reconciliation.py", "reconcile_payments", "Payment.objects.select_for_update"): (1,
        "The batch takes UPDATE if paid offline, the only branch that issues numbered receipts."),
}
STRENGTH_WRITERS = {
    "apps.integrations.notification_outbox.emit",
    "apps.makerspaces.limits.check_quota",
    "apps.makerspaces.limits_check.check_quota",
    "apps.makerspaces.limits_usage.add_storage",
    "apps.makerspaces.limits_usage.free_storage",
    "apps.payments.documents.issue_bill",
    "apps.payments.documents.issue_receipt",
    "apps.payments.documents.issue_credit_note",
    "apps.payments.services_refund_cases.open_due_case",
    "apps.payments.notifications_refund_cases.notify_refund_case",
    "apps.payments.refund_cancellation.cancel_or_hold",
}


def _tenant_models(trees):
    fields, bases = defaultdict(set), defaultdict(set)
    for tree in trees:
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            bases[node.name].update(map(_tail, node.bases))
            for stmt in node.body:
                if not isinstance(stmt, (ast.Assign, ast.AnnAssign)):
                    continue
                field = stmt.value
                if isinstance(field, ast.Call) and _tail(field.func) in {"ForeignKey", "OneToOneField"}:
                    target = field.args[0] if field.args else next(
                        (kw.value for kw in field.keywords if kw.arg == "to"), None,
                    )
                    if (_literal(target) or _tail(target)).rsplit(".", 1)[-1] == "Makerspace":
                        target = stmt.target if isinstance(stmt, ast.AnnAssign) else stmt.targets[0]
                        fields[node.name].update({_tail(target), f"{_tail(target)}_id"})
    while True:
        inherited = {name: {field for parent in parents for field in fields.get(parent, ())}
                     for name, parents in bases.items() if parents & fields.keys()}
        if all(value <= fields[name] for name, value in inherited.items()):
            break
        for name, value in inherited.items():
            fields[name].update(value)
    for model, field in {"MembershipTerm": "membership", "RefundCase": "payment"}.items():
        fields[model].update({field, f"{field}_id"})
    return fields


def _import_names(tree, relative):
    names = {}
    package = ("apps/" + relative).split("/")[:-1]
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level:
                prefix = package[:len(package) - node.level + 1]
                module = ".".join([*prefix, *filter(None, [module])])
            for item in node.names:
                names[item.asname or item.name] = f"{module}.{item.name}"
        elif isinstance(node, ast.Import):
            for item in node.names:
                if item.asname:
                    names[item.asname] = item.name
    return names


def _is_atomic(node, imports):
    return isinstance(node, ast.Call) and _qualified_name(node.func, imports) in TRANSACTION_CONTEXTS


def _qualified_name(node, imports):
    if isinstance(node, ast.Name):
        return imports.get(node.id, node.id)
    if isinstance(node, ast.Attribute):
        return f"{_qualified_name(node.value, imports)}.{node.attr}"
    return ""


def _sender_lock_preceded_by_fence(call, function, parents, imports):
    node = call
    while node is not function:
        parent = parents[node]
        for _, block in ast.iter_fields(parent):
            if not isinstance(block, list) or node not in block:
                continue
            for statement in block[:block.index(node)]:
                if (isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Call)
                        and _qualified_name(statement.value.func, imports) == "apps.core.lock_order.enter_pii_fence"):
                    return True
        node = parent
    return False


def test_whatsapp_sender_locks_declare_pii_scope():
    scope_free = {
        ("integrations/messaging/stops.py", "suppress_recipient"),  # Global suppression hash.
        ("integrations/messaging/correlation.py", "preserve_legacy_probe_deadline"),  # Retry deadline and state.
        ("integrations/notification_delivery_claim.py", "outgoing_attempt"),  # Attempt metadata.
        ("integrations/notification_delivery_claim.py", "release_unsubmitted_probe"),  # Global probe reservation.
    }
    checked = set()
    for path in (APPS / "integrations").rglob("*.py"):
        if "migrations" in path.parts:
            continue
        relative = path.relative_to(APPS).as_posix()
        source = path.read_text(encoding="utf-8-sig")
        if "lock_whatsapp_sender" not in source:
            continue
        tree = ast.parse(source)
        imports = _import_names(tree, relative)
        parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
        for call in ast.walk(tree):
            if (not isinstance(call, ast.Call)
                    or _qualified_name(call.func, imports) != "apps.integrations.messaging.locks.lock_whatsapp_sender"):
                continue
            function = parents[call]
            while not isinstance(function, ast.FunctionDef):
                function = parents[function]
            site = (relative, function.name)
            if site in scope_free:
                checked.add(site)
                continue
            scope = next((kw.value for kw in call.keywords if kw.arg == "makerspace_ids"), None)
            if scope is not None and not (isinstance(scope, (ast.Tuple, ast.List, ast.Set)) and not scope.elts):
                continue
            assert _sender_lock_preceded_by_fence(call, function, parents, imports), (
                f"{relative}:{call.lineno} must fence its PII tenants before taking the sender lock"
            )
    assert checked == scope_free


def test_whatsapp_sender_helper_fences_before_taking_the_advisory():
    relative = "integrations/messaging/locks.py"
    tree = ast.parse((APPS / relative).read_text(encoding="utf-8-sig"))
    helper = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "lock_whatsapp_sender")
    guard = next(node for node in helper.body if isinstance(node, ast.If) and _tail(node.test) == "makerspace_ids")
    fence = next(node.value for node in guard.body if isinstance(node, ast.Expr)
                 and isinstance(node.value, ast.Call) and _tail(node.value.func) == "enter_pii_fence")
    advisory = next(node for node in helper.body if isinstance(node, ast.Expr)
                    and isinstance(node.value, ast.Call) and _tail(node.value.func) == "advisory_lock")
    assert _tail(fence.args[0]) == "makerspace_ids"
    assert helper.body.index(guard) < helper.body.index(advisory)


def _called_name(call, imports, bindings):
    # Optional app hooks resolve a module or registered port and a literal method.
    hook = call.func
    if isinstance(hook, ast.Call) and _tail(hook.func) == "required_hook" and len(hook.args) == 2:
        receiver, name = hook.args[0], _literal(hook.args[1])
    elif isinstance(hook, ast.Attribute):
        receiver, name = hook.value, hook.attr
    else:
        return _qualified_name(hook, imports)
    if isinstance(receiver, ast.Name) and len(bindings.get(receiver.id, ())) == 1:
        receiver = bindings[receiver.id][0]
    if isinstance(receiver, ast.Attribute) and isinstance(receiver.value, ast.Call):
        port = (_qualified_name(receiver.value.func, imports), receiver.attr)
    elif isinstance(receiver, ast.Call) and _tail(receiver.func) == "getattr" and len(receiver.args) >= 2:
        instance = receiver.args[0]
        port = (_qualified_name(instance.func, imports), _literal(receiver.args[1])) if isinstance(instance, ast.Call) else ()
    else:
        port = ()
    target = PORT_IMPLEMENTATIONS.get(port) or _qualified_name(receiver, imports)
    return f"{target}.{name}" if name else ""


def _lock_strength(call, qualified, constants=None):
    options = {kw.arg: (constants or {}).get(_tail(kw.value), kw.value)
               if isinstance(kw.value, ast.Name) else kw.value for kw in call.keywords}
    if qualified == "apps.payments.event_payouts.transactions.command":
        # The cancellation prefix acquires the same host lock before the obligation.
        return 3
    if qualified == "apps.events.services_core._locked_event" and isinstance(options.get("lock_makerspace"), ast.Constant):
        return 3 if _literal_bool(options["lock_makerspace"]) else 2
    if qualified in CONDITIONAL_LOCK_WRAPPERS:
        flag, strength = CONDITIONAL_LOCK_WRAPPERS[qualified]
        return strength if _literal_bool(options.get(flag)) else None
    if qualified in LOCK_WRAPPERS:
        if qualified == "apps.events.services_core.lock_event_parent":
            return {"key_share": 1, "no_key": 2, "update": 3}.get(
                _literal(options.get("strength")), 2 if "strength" not in options else 0,
            )
        if _literal_bool(options.get("serialize_makerspace")):
            return 2
        return LOCK_WRAPPERS[qualified]
    if qualified == "apps.integrations.reminder_routing.lock_notification_makerspaces":
        name = "lock_makerspaces"
    elif qualified.startswith(ORDER_NAMESPACE):
        name = qualified.removeprefix(ORDER_NAMESPACE)
    else:
        return None
    if name not in TENANT_LOCKS:
        return None
    if name == "makerspace_write_boundary" and "no_key" not in options:
        return 2
    if name == "lock_domain_parent":
        strength = options.get("strength")
        return {"key_share": 1, "no_key": 2, "update": 3}.get(_literal(strength), 2 if strength is None else 0)
    if name in {"lock_makerspaces", "lock_audited_rows"}:
        serialize = options.get("serialize")
        if _literal_bool(options.get("for_pii")):
            return 2
        if name == "lock_audited_rows" or serialize is None:
            return 1
        return 2 if _literal_bool(serialize) else 1
    no_key = options.get("no_key")
    return 2 if _literal_bool(no_key) else 3 if no_key is None or isinstance(no_key, ast.Constant) else 0


def _literal_bool(node):
    return isinstance(node, ast.Constant) and node.value is True


def _boolean_value(node, constants):
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        value = _boolean_value(node.operand, constants)
        return not value if value is not None else None
    if isinstance(node, ast.Name):
        node = constants.get(node.id)
    if isinstance(node, ast.Constant) and type(node.value) is bool:
        return node.value
    return None


def _body_calls(node, constants, *, stop_at_yield=False):
    """Yield calls in evaluation order, pruning branches of literal arguments."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
        return
    if isinstance(node, (ast.If, ast.IfExp)) and (taken := _boolean_value(node.test, constants)) is not None:
        branch = node.body if taken else node.orelse
        children = (node.test, *branch) if isinstance(branch, list) else (node.test, branch)
    elif isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp)):
        children = (*node.generators, node.key, node.value) if isinstance(node, ast.DictComp) else (
            *node.generators, node.elt,
        )
    else:
        children = ast.iter_child_nodes(node)
    for child in children:
        yield from _body_calls(child, constants, stop_at_yield=stop_at_yield)
    if isinstance(node, ast.Call):
        yield node
    elif stop_at_yield and isinstance(node, (ast.Yield, ast.YieldFrom)):
        yield None


def _field_set(node, scope, index, external, seen=frozenset()):
    """Resolve literal field collections, including appends and returned constants."""
    _, owners, bindings, _, _ = index
    if node is None or node in seen:
        return {""}
    seen = seen | {node}
    if isinstance(node, ast.Constant):
        return {_literal(node)}
    if isinstance(node, ast.Starred):
        return _field_set(node.value, scope, index, external, seen)
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return {name for item in node.elts for name in _field_set(item, scope, index, external, seen)}
    if isinstance(node, ast.Name):
        local = scope
        while local not in (None, owners.get(local)) and node.id not in bindings[local]:
            local = owners.get(local)
        if local is None or node.id not in bindings[local]:
            return _serializer_field_set(node, scope, owners)
        values = list(bindings[local][node.id])
        for used in ast.walk(local):
            if isinstance(used, ast.Call) and isinstance(used.func, ast.Attribute) and (
                isinstance(used.func.value, ast.Name) and used.func.value.id == node.id
            ):
                if used.func.attr not in {"append", "extend"} or len(used.args) != 1:
                    return {""}
                values.extend(used.args)
        return {field for item in values for field in _field_set(item, local, index, external, seen)}
    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Name) and node.func.id in {"list", "tuple", "set"} and len(node.args) == 1:
            return _field_set(node.args[0], scope, index, external, seen)
        return external(node)
    return {""}


def _serializer_field_set(node, scope, owners):
    if node.id != "validated_data" or getattr(scope, "name", None) != "update":
        return {""}
    serializer = owners.get(scope)
    if not isinstance(serializer, ast.ClassDef) or not any(
        _tail(base) == "ModelSerializer" for base in serializer.bases
    ):
        return {""}
    meta = next((stmt for stmt in serializer.body if isinstance(stmt, ast.ClassDef) and stmt.name == "Meta"), None)
    if meta is None:
        return {""}
    options = {stmt.targets[0].id: stmt.value for stmt in meta.body
               if isinstance(stmt, ast.Assign) and isinstance(stmt.targets[0], ast.Name)}
    fields, readonly = options.get("fields"), options.get("read_only_fields")
    if not isinstance(fields, (ast.List, ast.Tuple)) or not isinstance(readonly, (ast.List, ast.Tuple)):
        return {""}
    writable = set(map(_literal, fields.elts)) - set(map(_literal, readonly.elts))
    for stmt in serializer.body:
        if not isinstance(stmt, ast.Assign) or not isinstance(stmt.value, ast.Call):
            continue
        name = _tail(stmt.targets[0])
        if name not in writable:
            continue
        for kw in stmt.value.keywords:
            if kw.arg == "source":
                writable.remove(name)
                source = _literal(kw.value)
                writable.add(source if source and source != "*" else "")
                break
    for stmt in ast.walk(scope):
        if isinstance(stmt, ast.Subscript) and _tail(stmt.value) == node.id and isinstance(stmt.ctx, ast.Store):
            writable.add(_literal(stmt.slice))
        if isinstance(stmt, ast.Call) and isinstance(stmt.func, ast.Attribute) and _tail(stmt.func.value) == node.id:
            if stmt.func.attr not in {"pop", "get", "items", "keys", "values"}:
                return {""}
    return writable


def _new_row_uses_tenant(node, fields, nullable, scope, index):
    if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp)):
        return _new_row_uses_tenant(node.elt, fields, nullable, scope, index)
    if isinstance(node, (ast.List, ast.Tuple)):
        return any(_new_row_uses_tenant(item, fields, nullable, scope, index) for item in node.elts)
    if isinstance(node, ast.Call) and _query_models(node.func, scope, index):
        if node.args or any(kw.arg is None for kw in node.keywords):
            return True
        provided = {kw.arg: kw.value for kw in node.keywords}
        for name in fields - {field for field in fields if field.endswith("_id")}:
            value = provided.get(name, provided.get(f"{name}_id"))
            if value is None and name in nullable or isinstance(value, ast.Constant) and value.value is None:
                continue
            return True
        return False
    return True


def _assigned_field_values(call, scope, index, fields):
    receiver = call.func.value
    if not isinstance(receiver, ast.Name):
        return {}
    assignments = {}
    for stmt in ast.walk(scope):
        if isinstance(stmt, ast.Assign) and index[1][stmt] is scope and stmt.lineno < call.lineno:
            for target in stmt.targets:
                if isinstance(target, ast.Attribute) and _tail(target.value) == receiver.id and target.attr in fields:
                    assignments[target.attr] = stmt.value
    return assignments


def _writes_tenant_fk(call, operation, models, tenant_fields, scope, index, external, nullable, fresh):
    # PostgreSQL checks the FK on insert or when its value changes. A narrow
    # update_fields/UPDATE that cannot touch it contributes no new parent lock.
    options = {kw.arg: kw.value for kw in call.keywords}
    fields = {field for model in models for field in tenant_fields.get(model, ())}
    if operation == "update":
        return None in options or bool(fields & options.keys())
    if operation in {"save", "bulk_update"}:
        changed = options.get("update_fields" if operation == "save" else "fields")
        if operation == "bulk_update" and len(call.args) >= 2:
            changed = call.args[1]
        if changed is not None:
            names = _field_set(changed, scope, index, external)
            changed_fields = fields & names
            if operation == "save" and changed_fields:
                assignments = _assigned_field_values(call, scope, index, changed_fields)
                changed_fields = {field for field in changed_fields if not fresh(assignments.get(field), scope)}
            return "" in names or bool(changed_fields)
        if operation == "save" and isinstance(call.func.value, ast.Name):
            receiver = call.func.value
            values = [value for value in index[2][scope].get(receiver.id, ())
                      if getattr(value, "lineno", 0) < call.lineno]
            if values and _new_row_before_save(receiver, values[-1], call, scope, index):
                return _new_row_uses_tenant(values[-1], fields, nullable, scope, index)
            if values and _only_changes_non_fk_columns(receiver, values[-1], call, scope, index, fields):
                return False
    if operation == "bulk_create" and call.args:
        return _new_row_uses_tenant(call.args[0], fields, nullable, scope, index)
    return True


def _only_changes_non_fk_columns(receiver, value, call, scope, index, fields):
    # A full save of a freshly locked instance leaves its FK unchanged unless
    # the reference escapes or the function assigns one of the FK attributes.
    if not any(isinstance(node, ast.Call) and _tail(node.func) == "select_for_update" for node in ast.walk(value)):
        return False
    parents = index[0]
    for node in ast.walk(scope):
        if not (isinstance(node, ast.Name) and node.id == receiver.id
                and value.end_lineno < node.lineno < call.lineno):
            continue
        parent = parents[node]
        if isinstance(parent, ast.Attribute) and (isinstance(parent.ctx, ast.Load) or parent.attr not in fields):
            if isinstance(parents.get(parent), ast.Call) and parents[parent].func is parent:
                if parent.attr not in {"set_password", "set_unusable_password"}:
                    return False
            continue
        if isinstance(parent, ast.Call) and _tail(parent.func) == "is_platform":
            continue
        return False
    return True


def _new_row_before_save(receiver, value, call, scope, index):
    """Only trust a constructor assigned in the save's own statement block."""
    parents = index[0]
    statement = parents.get(value)
    if not isinstance(statement, ast.Assign):
        return False
    save = call
    while not isinstance(save, ast.stmt):
        save = parents[save]
    block = parents[statement]
    while parents[save] is not block and save is not scope:
        save = parents[save]
    if save is scope:
        return False
    between = [step for step in ast.walk(block)
               if isinstance(step, ast.Name) and statement.end_lineno < step.lineno < call.lineno]
    for node in between:
        if node.id != receiver.id:
            continue
        parent = parents[node]
        if not (isinstance(parent, ast.Attribute) and parent.attr in {
            "set_password", "set_unusable_password", "full_clean",
        }):
            return False
    return True


def _fresh_makerspace(node, scope, index, factory, seen=frozenset()):
    """A newly inserted parent row is already protected by its creating transaction."""
    if node is None or node in seen:
        return False
    seen = seen | {node}
    if isinstance(node, ast.Name):
        values = [value for value in index[2][scope].get(node.id, ())
                  if getattr(value, "lineno", 0) < node.lineno]
        return bool(values) and _fresh_makerspace(max(values, key=lambda value: value.lineno), scope, index, factory, seen)
    if isinstance(node, ast.Attribute) and node.attr in {"pk", "id"}:
        return _fresh_makerspace(node.value, scope, index, factory, seen)
    if isinstance(node, ast.Call):
        receiver = node.func.value if isinstance(node.func, ast.Attribute) else None
        if _tail(node.func) == "create" and _tail(receiver) in MANAGERS and _tail(receiver.value) == "Makerspace":
            return True
        return factory(node, scope, index, seen)
    return False


def _always_evaluated(node):
    """The expression and every part of it that runs whenever it does.

    Not the body of a lambda or comprehension, a branch of `x if c else y`, or a later operand of and/or.
    """
    if isinstance(node, ast.Lambda | ast.ListComp | ast.SetComp | ast.DictComp | ast.GeneratorExp):
        return
    yield node
    if isinstance(node, ast.IfExp):
        parts = [node.test]
    elif isinstance(node, ast.BoolOp):
        parts = node.values[:1]
    else:
        parts = ast.iter_child_nodes(node)
    for part in parts:
        yield from _always_evaluated(part)


def _unconditional_calls(body):
    """Calls a function body always reaches, in order; stops at anything that may return early."""
    for stmt in body:
        if isinstance(stmt, (ast.With, ast.AsyncWith)):
            yield from _unconditional_calls(stmt.body)
        elif isinstance(stmt, (ast.Expr, ast.Assign, ast.AnnAssign, ast.Return)):
            if isinstance(stmt.value, ast.Call):
                yield from (node for node in _always_evaluated(stmt.value) if isinstance(node, ast.Call))
        if any(isinstance(node, ast.Return) for node in ast.walk(stmt)):
            return


class _AuditedProject:
    """Find statically resolved production callers, including imported aliases."""

    def __init__(self, trees, tenant_fields=None):
        self.trees = trees
        self.tenant_fields = tenant_fields if tenant_fields is not None else _tenant_models(trees.values())
        self.modules = {}
        self.exports = {}
        self.field_sets = {}
        self.tenant_factories = {}
        self.imports = {}
        self.nullable = defaultdict(set)
        self.functions = {}
        self.callers = defaultdict(set)
        self.references = set()
        self.scans = {}
        self.parents = {}
        self.inherited = {}
        for relative, tree in trees.items():
            module = "apps." + relative.removesuffix(".py").replace("/", ".")
            if module.endswith(".__init__"):
                module = module.removesuffix(".__init__")
            self.modules[module] = relative
            self.exports[module] = _import_names(ast.Module(
                body=[node for node in tree.body if isinstance(node, (ast.Import, ast.ImportFrom))],
                type_ignores=[],
            ), relative)
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    self.functions[f"{module}.{node.name}"] = relative, node
                if isinstance(node, ast.ClassDef):
                    for method in node.body:
                        if isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            self.functions[f"{module}.{node.name}.{method.name}"] = relative, method
        self.function_names = {name.rsplit(".", 1)[-1] for name in self.functions}
        for relative, tree in trees.items():
            self._index_callers(relative, tree)
            for cls in (node for node in tree.body if isinstance(node, ast.ClassDef)):
                for node in cls.body:
                    if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.Call):
                        continue
                    if _tail(node.value.func) not in {"ForeignKey", "OneToOneField"}:
                        continue
                    options = {kw.arg: kw.value for kw in node.value.keywords}
                    if _literal_bool(options.get("null")) and not set(options) & {"default", "db_default"}:
                        self.nullable[cls.name].add(_tail(node.targets[0]))

    def canonical(self, name):
        seen = set()
        while name not in seen and name not in self.functions:
            seen.add(name)
            module, _, exported = name.rpartition(".")
            target = self.exports.get(module, {}).get(exported)
            if target is None:
                break
            name = target
        return name

    def creates_makerspace(self, qualified):
        if qualified in self.tenant_factories:
            return self.tenant_factories[qualified]
        target = self.functions.get(qualified)
        if target is None:
            return False
        relative, function = target
        self.tenant_factories[qualified] = False
        if "Makerspace" not in {node.id for node in ast.walk(function) if isinstance(node, ast.Name)}:
            return False
        tree = self.trees[relative]
        index = _lexical_scopes(tree, ())
        imports = _import_names(tree, relative)
        factory = self.fresh_factory(imports)
        returns = index[3][function]
        self.tenant_factories[qualified] = bool(returns) and all(
            _fresh_makerspace(value, function, index, factory) for value in returns
        )
        return self.tenant_factories[qualified]

    def fresh_factory(self, imports):
        def factory(call, scope, index, seen):
            qualified = self.canonical(_qualified_name(call.func, imports))
            if qualified == "apps.makerspaces.space_kind.apply_kind_defaults" and len(call.args) >= 2:
                # Applies defaults to the same newly created space and returns it.
                return _fresh_makerspace(call.args[1], scope, index, factory, seen)
            return self.creates_makerspace(qualified)
        return factory

    def returned_fields(self, qualified):
        if qualified in self.field_sets:
            return self.field_sets[qualified]
        target = self.functions.get(qualified)
        if target is None:
            return {""}
        relative, function = target
        index = _lexical_scopes(self.trees[relative], ())
        values = index[3][function]
        result = {field for value in values for field in _field_set(value, function, index, lambda _: {""})}
        self.field_sets[qualified] = result or {""}
        return self.field_sets[qualified]

    def _index_callers(self, relative, tree):
        imports = self.imports[relative] = _import_names(tree, relative)
        parents, owners, bindings, _, _ = _lexical_scopes(tree, ())
        for node in ast.walk(tree):
            if isinstance(node, (ast.Name, ast.Attribute)) and (
                _tail(node) in self.function_names or _tail(node) in imports
            ):
                target = self.functions.get(self.canonical(_qualified_name(node, imports)))
                if target is not None:
                    self.references.add(target)
            if not isinstance(node, ast.Call):
                continue
            function = owners[node]
            if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            names = [_called_name(node, imports, bindings[function])]
            if isinstance(node.func, ast.Name):
                names += self._chosen_names(relative, bindings[function].get(node.func.id, ()))
            for name in names:
                if target := self.functions.get(self.canonical(name)):
                    self.callers[target].add(
                        (relative, function, self.invocation(relative, node, function, parents, imports)))

    def _chosen_names(self, relative, values):
        """The functions behind `run = one if flag else other`: the later `run(...)` calls either of them."""
        module = "apps." + relative.removesuffix(".py").replace("/", ".")
        imports = self.imports[relative]
        return [name if "." in (name := _qualified_name(arm, imports)) else f"{module}.{name}"
                for value in values if isinstance(value, ast.IfExp)
                for arm in (value.body, value.orelse) if isinstance(arm, (ast.Name, ast.Attribute))]

    def invocation(self, relative, call, function, parents, imports):
        node = call
        while node is not function:
            parent = parents[node]
            if isinstance(parent, ast.Lambda):
                argument = parents[parent]
                outer = parents[argument] if isinstance(argument, ast.keyword) else argument
                if isinstance(outer, ast.Call):
                    wrapper = self.canonical(_qualified_name(outer.func, imports))
                    if "." not in wrapper:
                        module = "apps." + relative.removesuffix(".py").replace("/", ".")
                        wrapper = f"{module}.{wrapper}"
                    keyword = argument.arg if isinstance(argument, ast.keyword) else None
                    if wrapper in INLINE_LAMBDAS and INLINE_LAMBDAS[wrapper] == keyword:
                        return outer
                break
            node = parent
        return call

    def unreferenced_lock_helper(self, relative, function):
        target = relative, function
        if self.callers[target] or target in self.references or function.decorator_list:
            return False
        imports = self.imports[relative]
        body = [stmt for stmt in function.body if not (
            isinstance(stmt, ast.Expr) and (
                _literal(stmt.value) or isinstance(stmt.value, ast.Call) and
                _qualified_name(stmt.value.func, imports) == "apps.payments.event_payouts.errors.require"
            )
        ) and not isinstance(stmt, ast.Assert)]
        if body and function.name.endswith("_locked") and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Call):
            if self.canonical(_qualified_name(body[0].value.func, imports)) == (
                "apps.events.staged_forms.transactions.require_outer"
            ):
                return True
        if len(body) != 1 or not isinstance(body[0], ast.Return) or not isinstance(body[0].value, ast.Call):
            return False
        call = body[0].value
        return (not call.args and len(call.keywords) == 1 and call.keywords[0].arg is None
                and function.args.kwarg is not None and _tail(call.keywords[0].value) == function.args.kwarg.arg)

    def register(self, relative, scan, parents):
        self.scans[relative] = scan
        self.parents[relative] = parents

    def scan(self, relative):
        return _audited_writer_hits(self.trees[relative], relative, self.tenant_fields, self)

    def helper_lock_strength(self, qualified):
        """The space lock an imported helper's own body takes on every path, one call deep (0 for none).

        Read from the body, never from the name: only a lock call in a statement the helper always runs
        counts, so one behind a condition, a loop, a `try` or an early `return` is not taken as held.
        """
        target = self.functions.get(self.canonical(qualified))
        if target is None:
            return 0
        relative, function = target
        imports = _import_names(self.trees[relative], relative)
        return max((_lock_strength(call, _qualified_name(call.func, imports)) or 0
                    for call in _unconditional_calls(function.body)), default=0)

    def inherited_strength(self, relative, function, seen=frozenset()):
        target = relative, function
        if entry := AUDITED_ENTRY_LOCKS.get((relative, function.name)):
            return entry[0]
        if target in self.inherited:
            return self.inherited[target]
        callers = [caller for caller in sorted(self.callers[target], key=lambda item: (item[0], item[2].lineno))
                   if not self.unreferenced_lock_helper(*caller[:2])]
        if not callers or target in seen:
            return 0
        strength = 3
        for caller in callers:
            strength = min(strength, self.strength_at(*caller, seen | {target}))
            if strength == 0:
                break
        self.inherited[target] = strength
        return strength

    def strength_at(self, relative, function, call, seen):
        if entry := AUDITED_CALL_STRENGTHS.get((relative, function.name, _tail(call.func))):
            return entry[0]
        trace = self.scans.get(relative)
        if trace is None:
            self.scan(relative)
            trace = self.scans[relative]
        held = defaultdict(list)
        serialize_flags = defaultdict(list)
        for node, kind, value, group, arms in trace(function):
            if node is call and kind == "callback":
                return value
            if node is call and kind == "invoke":
                strength = _preceding_strength(held[group], arms)
                if _serialized_for(serialize_flags[group], arms, call, self.parents[relative]):
                    strength = max(strength, 2)
                if strength < 3:
                    strength = max(strength, self.inherited_strength(relative, function, seen))
                callback_strength = next((v for n, k, v, _, _ in trace(function) if n is call and k == "callback"), 0)
                return max(strength, callback_strength)
            if kind == "tenant":
                held[group].append((arms, value))
                if flag := _serialize_flag(node):
                    serialize_flags[group].append((arms, flag))
        return 0


def _exits_block(statements):
    return bool(statements) and (
        isinstance(statements[-1], (ast.Return, ast.Raise, ast.Break, ast.Continue))
        or isinstance(statements[-1], ast.If)
        and _exits_block(statements[-1].body) and _exits_block(statements[-1].orelse)
    )


def _evaluated_operands(test, taken, invocation):
    if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
        return _evaluated_operands(test.operand, not taken, invocation)
    if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.And) == taken:
        evaluated = {}
        for operand in test.values:
            evaluated[(*invocation, operand)] = "evaluated"
            evaluated.update(_evaluated_operands(operand, taken, invocation))
        return evaluated
    return {}


def _result_guard(call, parents):
    """Recognize an immediate `if result is None: return/continue` admission check."""
    parent = parents[call]
    if isinstance(parent, ast.Assign) and len(parent.targets) == 1 and parent.value is call:
        siblings = parents[parent].body
        following = siblings[siblings.index(parent) + 1:] if parent in siblings else []
        test = following[0].test if following and isinstance(following[0], ast.If) else None
        target = parent.targets[0]
        names = target.elts if isinstance(target, ast.Tuple) else (target,)
        if not isinstance(test, ast.Compare) or ast.unparse(test.left) not in {ast.unparse(name) for name in names}:
            return None
    elif isinstance(parent, ast.Compare) and parent.left is call:
        test = parent
    else:
        return None
    guard = parents[test]
    if (isinstance(guard, ast.If) and guard.test is test and len(test.ops) == 1
            and isinstance(test.ops[0], ast.Is) and isinstance(test.comparators[0], ast.Constant)
            and test.comparators[0].value is None and _exits_block(guard.body)):
        return guard
    return None


def _branch_arms(node, parents, constants, invocation):
    arms = {}
    while (parent := parents.get(node)) is not None:
        if isinstance(node, ast.stmt):
            for _, block in ast.iter_fields(parent):
                if isinstance(block, list) and node in block:
                    for prior in block[:block.index(node)]:
                        if isinstance(prior, ast.If) and _boolean_value(prior.test, constants) is None:
                            if _exits_block(prior.body):
                                arms[(*invocation, prior)] = False
                                arms.update(_evaluated_operands(prior.test, False, invocation))
                            elif _exits_block(prior.orelse):
                                arms[(*invocation, prior)] = True
                                arms.update(_evaluated_operands(prior.test, True, invocation))
                        elif isinstance(prior, (ast.Try, ast.TryStar)) and all(
                            _exits_block(handler.body) for handler in prior.handlers
                        ):
                            arms[(*invocation, prior)] = "success"
                    break
        if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
            break
        key = (*invocation, parent)
        if isinstance(parent, (ast.If, ast.IfExp)) and _boolean_value(parent.test, constants) is None:
            if node is parent.body or isinstance(parent, ast.If) and node in parent.body:
                arms[key] = True
                arms.update(_evaluated_operands(parent.test, True, invocation))
            elif node is parent.orelse or isinstance(parent, ast.If) and node in parent.orelse:
                arms[key] = False
                arms.update(_evaluated_operands(parent.test, False, invocation))
        elif isinstance(parent, (ast.For, ast.AsyncFor, ast.While)):
            if node in parent.body:
                arms[key] = "body"
            elif node in parent.orelse:
                arms[key] = "else"
        elif isinstance(parent, (ast.Try, ast.TryStar)):
            if node in parent.body or node in parent.orelse:
                if parent.handlers or parent.finalbody:
                    arms[key] = "success"
            elif node in parent.handlers:
                arms[key] = node
        elif isinstance(parent, ast.Match) and node in parent.cases:
            arms[key] = node
        elif isinstance(parent, ast.BoolOp):
            for operand in parent.values[1:parent.values.index(node) + 1]:
                arms[(*invocation, operand)] = "evaluated"
        elif isinstance(parent, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            if node is not parent.generators[0]:
                arms[key] = "iteration"
        elif isinstance(parent, ast.comprehension):
            if node is not parent.iter:
                arms[(*invocation, parents[parent])] = "iteration"
        node = parent
    return arms


def _covers_paths(paths):
    """Every route must include a lock, including both arms at an if/else join."""
    if any(not path for path in paths):
        return True
    branch = next((key for path in paths for key, arm in path.items() if type(arm) is bool), None)
    if branch is None:
        return False
    return all(_covers_paths([
        {key: value for key, value in path.items() if key != branch}
        for path in paths if path.get(branch, arm) == arm
    ]) for arm in (True, False))


def _preceding_strength(held, arms):
    compatible = [({branch: arm for branch, arm in path.items() if branch not in arms}, value)
                  for path, value in held if all(arms.get(branch, arm) == arm for branch, arm in path.items())]
    for strength in sorted({value for _, value in compatible if value}, reverse=True):
        if _covers_paths([path for path, value in compatible if value >= strength]):
            return strength
    return 0


def _requires_flag(node, flag, parents):
    while (parent := parents.get(node)) is not None:
        if (isinstance(parent, ast.If) and node in parent.body
                or isinstance(parent, ast.IfExp) and node is parent.body):
            test = parent.test
            terms = test.values if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.And) else [test]
            if any(isinstance(term, ast.Name) and term.id == flag for term in terms):
                return True
        node = parent
    return False


def _serialize_flag(call):
    if isinstance(call, ast.Call) and _tail(call.func) == "lock_makerspaces":
        for value in (kw.value for kw in call.keywords if kw.arg == "serialize"):
            # `a or b` serializes whenever `a` holds; `and` promises nothing for either name alone.
            terms = value.values if isinstance(value, ast.BoolOp) and isinstance(value.op, ast.Or) else [value]
            return next((term.id for term in terms if isinstance(term, ast.Name)), None)
    return None


def _serialized_for(flags, arms, call, parents):
    return any(_preceding_strength([(path, 1)], arms) and _requires_flag(call, flag, parents)
               for path, flag in flags)


def _audited_writer_hits(tree, relative, tenant_fields, project=None):
    tenant_models = set(tenant_fields)
    index = _lexical_scopes(tree, tenant_models | {"AuditLog"})
    parents, owners, bindings, _, _ = index
    imports = _import_names(tree, relative)
    functions = {node for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
    local_calls = defaultdict(set)

    def qualified_name(node):
        name = _qualified_name(node, imports)
        if isinstance(node, ast.Name) and "." not in name:
            module = "apps." + relative.removesuffix(".py").replace("/", ".")
            local = f"{module}.{name}"
            if local in LOCK_WRAPPERS or local in RESULT_LOCK_WRAPPERS:
                return local
        return project.canonical(name) if project else name

    def external_fields(call):
        return project.returned_fields(qualified_name(call.func)) if project else {""}

    factory = project.fresh_factory(imports) if project else lambda *_: False

    def fresh_makerspace(node, scope):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and project:
            local = resolve(node.func.id, scope)
            if local is not None:
                module = "apps." + relative.removesuffix(".py").replace("/", ".")
                return project.creates_makerspace(f"{module}.{local.name}")
        return _fresh_makerspace(node, scope, index, factory)

    def resolve(operation, function, receiver=None):
        if receiver is None:
            scope = function
        elif isinstance(receiver, ast.Name) and receiver.id in {"self", "cls"}:
            scope = owners[function]
        else:
            return None
        while scope is not tree and operation not in bindings[scope]:
            scope = owners[scope]
        declared = [value for value in bindings[scope].get(operation, ()) if value in functions]
        return declared[0] if len(declared) == 1 else None

    def resolve_call(call, function):
        receiver = call.func.value if isinstance(call.func, ast.Attribute) else None
        return resolve(_tail(call.func), function, receiver)

    def is_context_manager(function):
        return function is not None and any(
            _qualified_name(dec, imports) == "contextlib.contextmanager" for dec in function.decorator_list
        )

    def transaction_group(node, function, inherited):
        if inherited is not None:
            return inherited
        if any(_qualified_name(dec.func if isinstance(dec, ast.Call) else dec, imports) == "django.db.transaction.atomic"
               for dec in function.decorator_list):
            return function
        group = None
        while node is not function:
            parent = parents[node]
            if isinstance(parent, (ast.With, ast.AsyncWith)) and (node in parent.body or node in parent.items):
                if any(
                    any(_is_atomic(expr, imports) for expr in ast.walk(item.context_expr))
                    or isinstance(item.context_expr, ast.Call) and (
                        _lock_strength(item.context_expr, qualified_name(item.context_expr.func)) is not None
                        or is_context_manager(resolve_call(item.context_expr, function))
                    )
                    for item in parent.items
                ):
                    group = parent
            node = parent
        return group

    def trace(function, ancestors=(), inherited=None, constants=None, invocation=(), *, context_entry=False):
        for decorator in function.decorator_list:
            node = decorator.func if isinstance(decorator, ast.Call) else decorator
            if _qualified_name(node, imports) == "apps.events.services_write_boundary.event_write":
                yield node, "tenant", 3, inherited or function, {}
                inherited = inherited or function
        constants = constants or {}
        for stmt in function.body:
            for call in _body_calls(stmt, constants, stop_at_yield=context_entry):
                if call is None:
                    return
                receiver = call.func.value if isinstance(call.func, ast.Attribute) else None
                operation = _tail(call.func)
                qualified = qualified_name(call.func)
                strength = _lock_strength(call, qualified, constants)
                group = transaction_group(call, function, inherited)
                arms = _branch_arms(call, parents, constants, invocation)
                yield call, "invoke", 0, group, arms
                if strength is not None:
                    yield call, "tenant", strength, group, arms
                elif qualified in RESULT_LOCK_WRAPPERS and (guard := _result_guard(call, parents)) is not None:
                    yield call, "tenant", RESULT_LOCK_WRAPPERS[qualified], group, arms | {(*invocation, guard): False}
                elif qualified in STRENGTH_WRITERS:
                    yield call, "strong writer", 2, group, arms
                elif project is not None and resolve_call(call, function) is None and (
                    imported := project.helper_lock_strength(qualified)
                ):
                    # With no transaction of the caller's, a lock the helper took ends when it returns.
                    yield call, "tenant", imported, group or call, arms
                elif qualified == "apps.audit.verification_runs.finish" or (
                    qualified == "apps.audit.services.record" and any(
                        kw.arg in {None, "makerspace"} and not (
                            isinstance(kw.value, ast.Constant) and kw.value.value is None
                        ) and not fresh_makerspace(kw.value, function) for kw in call.keywords
                    )
                ):
                    yield call, "audit", 1, group, arms
                elif receiver is not None and operation in TENANT_WRITES | {"select_for_update"}:
                    models = _query_models(receiver, function, index)
                    if models & tenant_models:
                        names = ", ".join(sorted(models & tenant_models))
                        if operation == "select_for_update":
                            if not has_child_contract(function, call):
                                kind = "conditional child" if child_strength(function, call) else "child"
                                yield call, kind, names, group, arms
                        elif operation in {"update", "bulk_update"} and group is not None:
                            yield call, "implicit child", names, group, arms
                    if operation in TENANT_WRITES and models & (tenant_models | {"AuditLog"}) and (
                        _writes_tenant_fk(call, operation, models, tenant_fields, function, index,
                                          external_fields, set.intersection(*(project.nullable[model] for model in models))
                                          if project and models else set(), fresh_makerspace)
                    ):
                        yield call, "writer", 1, group, arms
                helper = resolve_call(call, function)
                callback_arg = LOCK_CALLBACKS.get(qualified)
                if callback_arg is not None:
                    callback = next((kw.value for kw in call.keywords if kw.arg == callback_arg), None)
                    if isinstance(callback, ast.Name):
                        helper = resolve(callback.id, function)
                        group = group or call
                        yield call, "tenant", 3, group, arms
                        yield call, "callback", 3, group, arms
                if helper is not None and helper not in (function, *ancestors):
                    local_calls[helper].add((relative, function, call))
                    arguments = [*helper.args.posonlyargs, *helper.args.args]
                    values = dict(zip((arg.arg for arg in arguments[-len(helper.args.defaults):]),
                                      helper.args.defaults))
                    values.update(zip((arg.arg for arg in helper.args.kwonlyargs), helper.args.kw_defaults))
                    values.update(zip((arg.arg for arg in arguments), call.args))
                    values.update((kw.arg, kw.value) for kw in call.keywords if kw.arg)
                    values = {key: constants.get(value.id, value) if isinstance(value, ast.Name) else value
                              for key, value in values.items()}
                    for _, kind, value, helper_group, helper_arms in trace(
                        helper, (function, *ancestors), group, values, (*invocation, call),
                        context_entry=is_context_manager(helper),
                    ):
                        separate = group is None and helper_group is not None
                        if kind == "child" and has_child_contract(function, call):
                            continue
                        yield call, kind, value, (call, helper_group) if separate else helper_group, arms | helper_arms

    def has_child_contract(function, call):
        entry = AUDITED_CHILD_CONTRACTS.get((relative, function.name, ast.unparse(call.func)))
        return entry is not None and any(
            candidate.lineno < call.lineno and _tail(candidate.func) == entry[0]
            for stmt in function.body for candidate in _body_calls(stmt, {})
        )

    def child_strength(function, call):
        return AUDITED_CHILD_STRENGTHS.get((relative, function.name, ast.unparse(call.func)))

    if project is not None:
        project.register(relative, trace, parents)
        for call in (node for node in ast.walk(tree) if isinstance(node, ast.Call)):
            function = owners[call]
            if function not in functions:
                continue
            helper = resolve_call(call, function)
            callback_arg = LOCK_CALLBACKS.get(qualified_name(call.func))
            if callback_arg:
                callback = next((kw.value for kw in call.keywords if kw.arg == callback_arg), None)
                if isinstance(callback, ast.Name):
                    helper = resolve(callback.id, function)
            if helper is not None:
                invocation = project.invocation(relative, call, function, parents, imports)
                local_calls[helper].add((relative, function, invocation))
        for helper, callers in local_calls.items():
            project.callers[relative, helper].update(callers)

    def findings():
        for function in functions:
            yield from check(function)

    def check(function):
        if project is not None and project.unreferenced_lock_helper(relative, function):
            return
        steps = list(trace(function))
        needs = defaultdict(int)
        for _, kind, value, group, _ in steps:
            if kind in {"audit", "writer", "strong writer"}:
                needs[group] = max(needs[group], value)
        if not needs and not any(kind == "tenant" for _, kind, _, _, _ in steps):
            return
        inherited = 0
        if project is not None:
            inherited = project.inherited_strength(relative, function)
        held = defaultdict(list)
        serialize_flags = defaultdict(list)
        for position, (call, kind, value, group, arms) in enumerate(steps):
            if kind == "implicit child":
                # Autocommit updates release their lock before the next statement.
                # For implicit locks, require a later audit in the same lexical transaction.
                if not any(tx == group and later_kind == "audit" and owners[node] is function
                           and all(arms.get(branch, arm) == arm for branch, arm in path.items())
                           for node, later_kind, _, tx, path in steps[position + 1:]):
                    continue
                kind = "child"
            if kind not in {"tenant", "child", "conditional child"}:
                continue
            strength = max(inherited, _preceding_strength(held[group], arms))
            if kind == "conditional child":
                needed = min(needs[group], 1)
                kind = "child"
            else:
                needed = needs[group]
            if kind == "tenant":
                if (strength and value > strength and isinstance(call, ast.Call)
                        and _lock_strength(call, qualified_name(call.func)) is not None):
                    yield call.lineno, function.name, f"makerspace lock upgrade ({strength} to {value})"
                held[group].append((arms, value))
                if flag := _serialize_flag(call):
                    serialize_flags[group].append((arms, flag))
            if kind == "child" and needed and not strength:
                if project is None or function not in local_calls or inherited or owners[function] is tree:
                    yield call.lineno, function.name, f"{value} lock needs a preceding makerspace lock"
            if kind == "child" and needed == 2 and strength == 1:
                strong_calls = [node for node, kind, _, tx, _ in steps if tx == group and kind == "strong writer"]
                if not any(_preceding_strength([(lock, 1)], arms) and
                           all(_requires_flag(node, flag, parents) for node in strong_calls)
                           for lock, flag in serialize_flags[group]):
                    yield call.lineno, function.name, f"{value} lock needs makerspace NO KEY UPDATE for a later writer"

    return findings()


def test_makerspace_fk_writers_lock_tenant_first():
    sources = {path.relative_to(APPS).as_posix(): path.read_text(encoding="utf-8-sig")
               for path in sorted(APPS.rglob("*.py")) if "migrations" not in path.relative_to(APPS).parts}
    trees = {relative: ast.parse(source) for relative, source in sources.items()}
    project = _AuditedProject(trees)
    markers = ("select_for_update", ".update", ".bulk_update", *TENANT_LOCKS,
               *(name.rsplit(".", 1)[-1] for name in LOCK_WRAPPERS))
    hits = sorted({
        f"{relative}:{line} {function}: {finding}"
        for relative, source in sources.items()
        if relative != CENTRAL and any(name in source for name in markers)
        for line, function, finding in project.scan(relative)
    })
    hits = unregistered(hits, trees)
    assert not hits, "Acquire makerspace rows before audited child writers:\n" + "\n".join(hits)


def test_guard_follows_an_imported_helper_only_when_its_body_locks():
    helper = """\
from apps.core.lock_order import lock_makerspaces

def takes(ids):
    prepare(ids)
    with context():
        lock_makerspaces(ids, role="pii_write", serialize=True)

def lock_named_but_does_not(ids):
    prepare(ids)

def takes_sometimes(ids):
    if ids:
        lock_makerspaces(ids, role="write", serialize=True)

def may_leave_first(ids):
    if not ids:
        return
    lock_makerspaces(ids, role="write", serialize=True)

def locks_after_commit(ids):
    transaction.on_commit(lambda: lock_makerspaces(ids, role="write", serialize=True))

def locks_in_one_branch(ids):
    use(lock_makerspaces(ids, role="write", serialize=True) if ids else None)

def locks_in_a_later_operand(ids):
    use(ids and lock_makerspaces(ids, role="write", serialize=True))

def locks_once_per_item(ids):
    use(lock_makerspaces([pk], role="write", serialize=True) for pk in ids)
"""
    caller = """\
from django.db import models, transaction
from apps.audit.services import record

class Item(models.Model):
    makerspace = models.ForeignKey("makerspaces.Makerspace", on_delete=models.PROTECT)

@transaction.atomic
def followed(ids, pk, space):
    from apps.example.helpers import takes
    takes(ids)
    row = Item.objects.select_for_update().get(pk=pk)
    record(None, "item.saved", makerspace=space)
"""
    autocommit = caller.replace("@transaction.atomic\ndef followed", "def after_autocommit").replace(
        "    row = Item", "    with transaction.atomic():\n     row = Item").replace("    record(None", "     record(None")
    probes = {name: caller.replace("followed", f"after_{name}").replace("takes", name)
              for name in ("lock_named_but_does_not", "takes_sometimes", "may_leave_first", "locks_after_commit",
                           "locks_in_one_branch", "locks_in_a_later_operand", "locks_once_per_item")}
    probes["autocommit"] = autocommit
    sources = {"example/helpers.py": helper, "example/api.py": caller,
               **{f"example/{name}.py": source for name, source in probes.items()}}
    project = _AuditedProject({name: ast.parse(source) for name, source in sources.items()})
    assert list(project.scan("example/api.py")) == []
    for name in probes:
        assert [finding for _, _, finding in project.scan(f"example/{name}.py")] == [
            "Item lock needs a preceding makerspace lock",
        ], name


def test_guard_counts_a_call_through_a_chosen_function_as_a_caller():
    claim = """\
from django.db import transaction
from apps.core.lock_order import lock_makerspaces

@transaction.atomic
def claim(space):
    lock_makerspaces((space,), role="write", serialize=True)
"""
    runner = """\
from django.db import transaction
from apps.core.lock_order import lock_makerspaces
from apps.example.claim import claim

def chunk(space):
    claim(space)

@transaction.atomic
def direct(space):
    lock_makerspaces((space,), role="write")
    chunk(space)

def run(space, is_direct):
    process = direct if is_direct else chunk
    process(space)
"""
    def findings(source):
        sources = {"example/claim.py": claim, "example/runner.py": source}
        project = _AuditedProject({name: ast.parse(text) for name, text in sources.items()})
        return [finding for _, _, finding in project.scan("example/claim.py")]

    assert findings(runner) == []  # `run` reaches `chunk` with no lock held, so not every caller holds one
    # Wrong forms still fail: the only caller holds the weak lock, also when it chooses the function first.
    only_locked = runner.split("def run(")[0]
    assert findings(only_locked) == ["makerspace lock upgrade (1 to 2)"]
    assert findings(only_locked + """def run(space, is_direct):
    with transaction.atomic():
        lock_makerspaces((space,), role="write")
        process = direct if is_direct else chunk
        process(space)
""") == ["makerspace lock upgrade (1 to 2)"]


def test_guard_reads_a_serialize_flag_through_or_but_not_and():
    def flag(source):
        return _serialize_flag(ast.parse(source).body[0].value)

    assert flag("lock_makerspaces(ids, serialize=attach)") == "attach"
    assert flag("lock_makerspaces(ids, serialize=attach or bool(key))") == "attach"
    assert flag("lock_makerspaces(ids, serialize=attach and bool(key))") is None
    assert flag("lock_makerspaces(ids, serialize=bool(key))") is None


def test_guard_checks_audited_helpers_and_refund_document_lock_strength():
    source = """\
from apps.audit import services as audit
from apps.core.lock_order import lock_makerspace as lock_space, lock_makerspaces
from apps.payments.documents import issue_receipt
from apps.payments.models import Payment as Charge

class Payment(models.Model):
    tenant = models.ForeignKey("makerspaces.Makerspace", on_delete=models.PROTECT)

def locked_charge(pk):
    return Charge.objects.filter(pk=pk).select_for_update().get()

def append_audit(row):
    audit.record(None, "payment.example", makerspace=row.tenant)

def late(space_id, pk):
    row = locked_charge(pk)
    lock_space(space_id)
    append_audit(row)

def weak(space_id, pk):
    lock_makerspaces((space_id,))
    issue_receipt(locked_charge(pk))

def upgrade(space_id):
    lock_space(space_id, no_key=True)
    lock_space(space_id)

def ordered(space_id, pk):
    lock_space(space_id)
    lock_space(space_id, no_key=True)
    append_audit(locked_charge(pk))

def creates_child(pk):
    row = locked_charge(pk)
    Charge.objects.create(tenant=row.tenant)

def relocates_child(pk, tenant):
    row = locked_charge(pk)
    Charge.objects.filter(pk=row.pk).update(tenant=tenant)

def record_global(pk):
    row = locked_charge(pk)
    audit.record(None, "system.example", target=row)
"""
    tree = ast.parse(source)
    models = _tenant_models([tree])
    assert models["Payment"] == {"tenant", "tenant_id"}
    assert {(name, finding) for _, name, finding in _audited_writer_hits(tree, "probe.py", models)} == {
        ("late", "Payment lock needs a preceding makerspace lock"),
        ("weak", "Payment lock needs makerspace NO KEY UPDATE for a later writer"),
        ("upgrade", "makerspace lock upgrade (2 to 3)"),
        ("creates_child", "Payment lock needs a preceding makerspace lock"),
        ("relocates_child", "Payment lock needs a preceding makerspace lock"),
    }



def test_audited_guard_resolves_imported_callers_and_checks_each_entry():
    service = """\
from django.db import models
from apps.audit.services import record

class Item(models.Model):
    makerspace = models.ForeignKey("makerspaces.Makerspace", on_delete=models.PROTECT)

def write(pk):
    row = Item.objects.select_for_update().get(pk=pk)
    record(None, "item.saved", makerspace=row.makerspace)
"""
    callers = """\
from django.db import transaction
from apps.core.lock_order import lock_makerspaces
from apps.example.api import change as write_item

@transaction.atomic
def safe(space_id, pk):
    lock_makerspaces((space_id,))
    write_item(pk)
"""
    sources = {
        "example/service.py": service,
        "example/api.py": "from .service import write as change",
        "example/callers.py": callers,
    }
    project = _AuditedProject({relative: ast.parse(source) for relative, source in sources.items()})
    assert list(project.scan("example/service.py")) == []

    sources["example/callers.py"] += "\ndef unsafe(pk):\n    write_item(pk)\n"
    project = _AuditedProject({relative: ast.parse(source) for relative, source in sources.items()})
    assert list(project.scan("example/service.py")) == [
        (8, "write", "Item lock needs a preceding makerspace lock"),
    ]


def test_audited_guard_keeps_context_and_excludes_other_if_arm():
    source = """\
from contextlib import contextmanager
from django.db import transaction
from apps.audit.services import record
from apps.core.lock_order import lock_makerspaces

@contextmanager
def boundary(space_id):
    with transaction.atomic():
        lock_makerspaces((space_id,))
        yield

def safe(space_id, pk):
    with boundary(space_id):
        row = Item.objects.select_for_update().get(pk=pk)
        record(None, "item.changed", makerspace=row.makerspace)

def unsafe(space_id, pk, prepare_only):
    with transaction.atomic():
        if prepare_only:
            lock_makerspaces((space_id,))
        else:
            row = Item.objects.select_for_update().get(pk=pk)
            record(None, "item.changed", makerspace=row.makerspace)
"""
    models = {"Item": {"makerspace", "makerspace_id"}}
    assert list(_audited_writer_hits(ast.parse(source), "example.py", models)) == [
        (22, "unsafe", "Item lock needs a preceding makerspace lock"),
    ]


def test_audited_guard_checks_values_written_to_makerspace_fk():
    source = """\
from django.db import transaction

@transaction.atomic
def edit(pk):
    row = Item.objects.select_for_update().get(pk=pk)
    changed = ["name"]
    changed.append("updated_at")
    row.save(update_fields=changed)

@transaction.atomic
def relocate(pk, tenant):
    row = Item.objects.select_for_update().get(pk=pk)
    changed = ["name"]
    changed.append("makerspace_id")
    row.makerspace_id = tenant
    row.save(update_fields=changed)

@transaction.atomic
def insert_into_new_space(pk):
    row = Item.objects.select_for_update().get(pk=pk)
    target = Makerspace.objects.create(name="New space")
    row.makerspace = target
    row.save(update_fields=["makerspace"])
"""
    models = {"Item": {"makerspace", "makerspace_id"}}
    assert list(_audited_writer_hits(ast.parse(source), "example.py", models)) == [
        (12, "relocate", "Item lock needs a preceding makerspace lock"),
    ]


def test_audited_guard_requires_dominance_at_a_branch_join_and_for_updates():
    source = """\
from django.db import transaction
from apps.audit.services import record
from apps.core.lock_order import lock_makerspaces

@transaction.atomic
def only_one_arm(space_id, pk, reject):
    if reject:
        lock_makerspaces((space_id,), serialize=True)
    row = Item.objects.select_for_update().get(pk=pk)
    record(None, "item.changed", makerspace=row.makerspace)

@transaction.atomic
def both_arms(space_id, pk, reject):
    if reject:
        lock_makerspaces((space_id,), serialize=True)
    else:
        lock_makerspaces((space_id,))
    row = Item.objects.select_for_update().get(pk=pk)
    record(None, "item.changed", makerspace=row.makerspace)

@transaction.atomic
def enclosing_block(space_id, pk, changed):
    lock_makerspaces((space_id,))
    if changed:
        Item.objects.filter(pk=pk).update(name="ready")
        record(None, "item.changed", makerspace=space_id)

@transaction.atomic
def unprotected_update(space_id, pk):
    if Item.objects.filter(pk=pk).update(name="ready"):
        record(None, "item.changed", makerspace=space_id)
"""
    models = {"Item": {"makerspace", "makerspace_id"}}
    assert sorted(_audited_writer_hits(ast.parse(source), "example.py", models)) == [
        (9, "only_one_arm", "Item lock needs a preceding makerspace lock"),
        (30, "unprotected_update", "Item lock needs a preceding makerspace lock"),
    ]


def test_audited_guard_rejects_optional_helper_locks_and_context_exit_locks():
    source = """\
from contextlib import contextmanager
from django.db import transaction
from apps.audit.services import record
from apps.core.lock_order import lock_makerspaces

def maybe_lock(space_id, prepare):
    if prepare:
        lock_makerspaces((space_id,))

@contextmanager
def late_boundary(space_id):
    with transaction.atomic():
        yield
        lock_makerspaces((space_id,))

@transaction.atomic
def optional_helper(space_id, pk, prepare):
    maybe_lock(space_id, prepare)
    Item.objects.select_for_update().get(pk=pk)
    record(None, "item.changed", makerspace=space_id)

def after_yield(space_id, pk):
    with late_boundary(space_id):
        Item.objects.select_for_update().get(pk=pk)
        record(None, "item.changed", makerspace=space_id)
"""
    models = {"Item": {"makerspace", "makerspace_id"}}
    assert sorted(_audited_writer_hits(ast.parse(source), "example.py", models)) == [
        (19, "optional_helper", "Item lock needs a preceding makerspace lock"),
        (24, "after_yield", "Item lock needs a preceding makerspace lock"),
    ]


MAKERSPACE_WRITE_BOUNDARY = ORDER_NAMESPACE + "makerspace_write_boundary"
EVENT_WRITE_BOUNDARY = "apps.events.services_write_boundary.write_boundary"
EVENT_WRITE_DECORATOR = "apps.events.services_write_boundary.event_write"
MAKERSPACE_ROW_LOCK = ORDER_NAMESPACE + "lock_makerspace_rows"

# The fx-red58-b caller decisions put the event host in the write set by default.
# These are the writers whose tenant IDs come from a transfer, a batch, or domain
# discovery. Keep the required expressions here, separate from the lock/PII sets.
DISCOVERED_WRITE_TENANTS = {
    ("makerspaces/application_files_erase.py", "_delete_row"): {"makerspace_id"},
    ("makerspaces/application_files_erase.py", "run_sweep"): {"tenant_id"},
    ("boxes/rebind.py", "rebind_qr_target"): {"current.makerspace_id", "target_space_id"},
    ("boxes/services.py", "revoke_qr_code"): {"qr.makerspace_id"},
    ("boxes/services_scans.py", "record_scan"): {"qr.makerspace_id"},
    ("events/guest_pass_registration.py", "release_event_pass"): {"space.pk"},
    ("events/collaborator_services.py", "invite_collaborators"): {"event.makerspace_id", "current_ids ^ candidate_ids"},
    ("events/collaborator_services.py", "remove_collaborator"): {"host_id", "partner_id"},
    ("events/collaborator_services.py", "respond_to_invitation"): {"collaborator.makerspace_id"},
    ("events/services_event_details.py", "create_event"): {"makerspace.pk", "partners.values()"},
    ("events/services_series_collaboration.py", "lock_series_for_materialization"): {"host_id", "projected"},
    ("events/services_series_collaboration.py", "invite_collaborators"): {"host_id", "requested_ids ^ current_ids"},
    ("events/services_series_collaboration.py", "remove_collaborator"): {"host_id", "partner_id"},
    ("events/services_series_collaboration.py", "respond"): {"host_id", "collaborator.makerspace_id"},
    ("events/services_write_boundary.py", "write_boundary"): {"write_tenants"},
    ("events/services_write_boundary.py", "run"): {
        "target.makerspace_id",
        "{host} if extra_writes is None else {host, *extra_writes(type(target).objects.get(pk=target.pk), values)}",
    },
    ("admin_api/bulk_decisions.py", "prepare"): {"{event.makerspace_id for event in events.values()}"},
    ("event_reimbursements/transactions.py", "command"): {"seed.makerspace_id"},
    # `space` is `spaces[tenant]`, the row the boundary returned for the one tenant it admits.
    ("accounts/account_purge_objects.py", "release_quota"): {"tenant"},
    # The only write is the queued round itself, which carries the space it was queued for.
    ("events/attendance_confirmation.py", "_deliver_admitted"): {"round_.makerspace_id"},
}
EVENT_PARTNER_DISCOVERY = {
    ("events/services_series_lifecycle.py", "publish_series"): "_publish_writes",
    ("events/services_series_update.py", "update_series"): "_edit_writes",
    ("events/services_deletion.py", "delete_draft"): "_deleted_collaborators",
}


def _admission_terms(node, bindings):
    """Expand simple local aliases, literal collections and unions to required terms."""
    if node is None:
        return set()
    expression = ast.unparse(node)
    if isinstance(node, ast.Name) and node.id in bindings:
        return {expression} | _admission_terms(bindings[node.id], {k: v for k, v in bindings.items() if k != node.id})
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        return set().union(*(_admission_terms(item, bindings) for item in node.elts))
    if isinstance(node, ast.Starred):
        return _admission_terms(node.value, bindings)
    if isinstance(node, ast.IfExp):
        return {expression} | (_admission_terms(node.body, bindings) & _admission_terms(node.orelse, bindings))
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return _admission_terms(node.left, bindings) | _admission_terms(node.right, bindings)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Sub) and ast.unparse(node.right) == "{None}":
        return _admission_terms(node.left, bindings)
    return {expression}


def _explicit_write_tenants(calls, bindings):
    """Recognize tenant IDs passed to ORM writes and to their inline filters."""
    tenants = set()
    for call in calls:
        # An audit entry is a row of the tenant it names, so `record(..., makerspace=x)` writes x.
        if _tail(call.func) not in TENANT_WRITES | {"delete", "record"}:
            continue
        while isinstance(call, ast.Call):
            for keyword in call.keywords:
                if keyword.arg == "makerspace" and not (
                        isinstance(keyword.value, ast.Constant) and keyword.value.value is None):
                    relation = ast.unparse(keyword.value)
                    suffix = "_id" if _tail(keyword.value) == "makerspace" else ".pk"
                    tenants.add(relation + suffix)
                elif keyword.arg == "makerspace_id":
                    tenants.add(ast.unparse(keyword.value))
                elif keyword.arg == "makerspace_id__in":
                    tenants.update(_admission_terms(keyword.value, bindings))
            call = call.func.value if isinstance(call.func, ast.Attribute) else None
    return tenants


def _boundary_writes(role, ids, bindings):
    if isinstance(role, ast.Name) and role.id in bindings:
        return _boundary_writes(bindings[role.id], ids, {k: v for k, v in bindings.items() if k != role.id})
    if isinstance(role, ast.Call) and _tail(role.func) == "tenant_roles":
        return _admission_terms(next((kw.value for kw in role.keywords if kw.arg == "write_tenants"), None), bindings)
    if isinstance(role, ast.Dict):
        return set().union(*(_admission_terms(key, bindings) for key, value in zip(role.keys, role.values)
                             if isinstance(value, ast.Constant) and value.value == "write"))
    if isinstance(role, ast.Constant) and role.value == "write":
        return _admission_terms(ids, bindings)
    return set()


def _write_admission_findings(tree, relative):
    """Scan the reviewed event boundaries and explicit tenant IDs in new core callers.

    The AST cannot infer related-row ownership, queryset contents, cascades, or every
    delegated update. The reviewed dynamic sites supply those contracts explicitly.
    Review dynamic row-lock calls where the writers discover more than one role.
    """
    imports = _import_names(tree, relative)
    imports.setdefault("write_boundary", EVENT_WRITE_BOUNDARY if relative == "events/services_write_boundary.py" else "write_boundary")
    functions = defaultdict(list)
    _, owners, *_ = _lexical_scopes(tree)
    for node, owner in owners.items():
        if isinstance(owner, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions[owner].append(node)
    checked = set()
    for function, nodes in functions.items():
        site = (relative, function.name)
        calls = [node for node in nodes if isinstance(node, ast.Call)]
        assignments = defaultdict(list)
        for node in nodes:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        assignments[target.id].append(node.value)
        bindings = {name: values[0] for name, values in assignments.items() if len(values) == 1}
        for call in calls:
            boundary = _qualified_name(call.func, imports)
            reviewed_row_lock = boundary == MAKERSPACE_ROW_LOCK and site in DISCOVERED_WRITE_TENANTS
            if not reviewed_row_lock and boundary not in {EVENT_WRITE_BOUNDARY, MAKERSPACE_WRITE_BOUNDARY}:
                continue
            checked.add(site)
            keywords = {kw.arg: kw.value for kw in call.keywords}
            target = call.args[0] if call.args else keywords.get("target")
            expected = DISCOVERED_WRITE_TENANTS.get(site)
            if boundary == MAKERSPACE_WRITE_BOUNDARY and expected is None:
                expected = _explicit_write_tenants(calls, bindings)
                if not expected:
                    yield f"{relative}:{call.lineno}: {function.name} needs a reviewed tenant write scope"
            if boundary == EVENT_WRITE_BOUNDARY:
                if not {"lock_only_tenants", "pii_tenants"} <= keywords.keys():
                    yield f"{relative}:{call.lineno}: {function.name} must declare all three tenant roles"
                if expected is None:
                    # Staff grant adapters take their host from the scoped grant or invitation.
                    if isinstance(target, ast.Call) and _tail(target.func) == "_target":
                        target = target.args[0]
                    expected = {ast.unparse(target) + ".makerspace_id"}
            admitted = (_admission_terms(keywords.get("write_tenants"), bindings) if boundary == EVENT_WRITE_BOUNDARY
                        else _boundary_writes(keywords.get("role"), target, bindings))
            missing = expected - admitted
            if missing:
                yield f"{relative}:{call.lineno}: {function.name} write_tenants missing {', '.join(sorted(missing))}"
        if discovery := EVENT_PARTNER_DISCOVERY.get(site):
            if not any(isinstance(decorator, ast.Call)
                       and _qualified_name(decorator.func, imports) == EVENT_WRITE_DECORATOR
                       and any(kw.arg == "extra_writes" and _tail(kw.value) == discovery for kw in decorator.keywords)
                       for decorator in function.decorator_list):
                yield f"{relative}:{function.lineno}: {function.name} must declare partner writes through {discovery}"
    for path, function in DISCOVERED_WRITE_TENANTS.keys() - checked:
        if path == relative:
            yield f"{relative}: {function} must use a tenant write boundary"


def test_write_boundaries_cover_the_tenants_they_mutate():
    required_paths = {path for path, _ in DISCOVERED_WRITE_TENANTS.keys() | EVENT_PARTNER_DISCOVERY.keys()}
    findings = []
    for path in sorted(APPS.rglob("*.py")):
        relative = path.relative_to(APPS).as_posix()
        if "migrations" in path.relative_to(APPS).parts:
            continue
        source = path.read_text(encoding="utf-8-sig")
        if relative in required_paths or "write_boundary" in source:
            findings.extend(_write_admission_findings(ast.parse(source), relative))
    assert not findings, "Admit every tenant written by the transaction:\n" + "\n".join(sorted(findings))


def test_write_scope_guard_counts_the_audit_entry_of_a_boundary_as_a_tenant_write():
    source = """\
from apps.audit import services as audit
from apps.core.lock_order import makerspace_write_boundary

def download(actor, event, other):
    with makerspace_write_boundary((other.makerspace_id,), role="write"):
        audit.record(actor, "event.downloaded", makerspace=event.makerspace, target=event)
"""
    assert list(_write_admission_findings(ast.parse(source), "probe.py")) == [
        "probe.py:5: download write_tenants missing event.makerspace_id",
    ]
    fixed = source.replace("(other.makerspace_id,)", "(event.makerspace_id,)")
    assert list(_write_admission_findings(ast.parse(fixed), "probe.py")) == []


def test_write_scope_guard_detects_a_locked_but_unadmitted_destination():
    source = """\
from apps.core.lock_order import makerspace_write_boundary as boundary

def transfer(source_id, destination_id):
    spaces = (source_id, destination_id)
    with boundary(spaces, role={source_id: "write", destination_id: "lock_only"}, pii_tenants=spaces):
        Item.objects.filter(makerspace_id=source_id).update(makerspace_id=destination_id)
"""
    assert list(_write_admission_findings(ast.parse(source), "probe.py")) == [
        "probe.py:5: transfer write_tenants missing destination_id",
    ]
    fixed = source.replace('destination_id: "lock_only"', 'destination_id: "write"')
    assert list(_write_admission_findings(ast.parse(fixed), "probe.py")) == []


def test_makerspace_lock_calls_declare_a_role():
    qualified = {ORDER_NAMESPACE + name for name in TENANT_LOCKS}
    qualified.add("apps.integrations.reminder_routing.lock_notification_makerspaces")
    findings = []
    for path in sorted(APPS.rglob("*.py")):
        relative = path.relative_to(APPS).as_posix()
        if "migrations" in path.relative_to(APPS).parts or relative == CENTRAL:
            continue
        source = path.read_text(encoding="utf-8-sig")
        if "lock_order" not in source and "lock_notification_makerspaces" not in source:
            continue
        tree = ast.parse(source)
        imports = _import_names(tree, relative)
        for call in ast.walk(tree):
            if isinstance(call, ast.Call) and _qualified_name(call.func, imports) in qualified:
                if not any(kw.arg == "role" for kw in call.keywords):
                    findings.append(f"{relative}:{call.lineno}: {_tail(call.func)}")
    assert not findings, "Declare a role for every makerspace lock:\n" + "\n".join(findings)


def test_a_lock_finding_names_both_acquisitions():
    from tests.lock_order_tracker import describe

    findings = describe(["default: a after b"] * 2, [["tests/x.py:2:test_x"]] * 2, [[]] * 2)
    assert findings == "default: a after b\n  taken at: tests/x.py:2:test_x\n  held from: no project frame"
