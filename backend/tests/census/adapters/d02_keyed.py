"""Generic keyed-receipt replay oracle derived from the implementing source (round 6).

Decisions 573/576: one code-derived oracle per protocol SHAPE, not per route. A
writer qualifies only when ONE reachable function holds all three facts:

1. a receipt lookup ``X = <Model>.objects.filter|get(..., <key field>=...)`` whose
   keyword is an operation identity (operation_uuid/operation_id/idempotency_key/
   client_command_id) and whose model resolves to a real model class;
2. a refusal that reads ``X.<stored digest>`` (an attribute naming sha256/digest/
   fingerprint) and raises/fails with a literal ``*conflict`` code;
3. that refusal's HTTP status resolves statically to exactly 409 (explicit
   ``status=``, a ``require(..., status=409)`` default, or the exception class).

The HTTP census then proves: the first request succeeds with the declared status
and no error code; exactly one receipt row carries the key; an identical retry
returns the identical status and body with no further effect (rows, money, audit,
outbound callbacks); a changed body under the same key answers the derived
(409, code) with no effect. Nothing is learned from a response.
"""
import ast
import re
from dataclasses import dataclass

from tests.census.source_census_D02 import dotted, imports

KEY_FIELDS = frozenset({"operation_uuid", "operation_id", "idempotency_key", "client_command_id"})
DIGEST_WORDS = ("sha256", "digest", "fingerprint")
# A receipt whose stored intent IS its only input field (member_leave.py:72).
# Only certified for a single-input writer: see require_single_intent.
STORED_INTENT = frozenset({"expected_version"})
RESULT_FIELDS = ("result", "response_reference", "response_metadata")


def assert_reference(model, stored, data, status):
    """Reviewed result protocols; an unknown/empty shape is an explicit gap."""
    from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter
    if not isinstance(stored, dict) or not stored or not isinstance(data, dict):
        raise UnsupportedAdapter(f"{model}: missing stored result object")
    internal = set()
    from tests.census.adapters import d02_keyed_payout as payout
    if model.lower() == "payments.eventpayoutcommandreceipt" and payout.is_file_created(stored, data):
        return payout.assert_file_created(stored, data)
    if model.lower() in {"events.eventcredentialcommand", "events.eventcertificatelibrarycommand"}:
        from tests.census.adapters.d02_event_results import assert_credential
        return assert_credential(stored, data)
    if model.lower() == "accounts.saveddetailcommandreceipt":
        shapes = ({"field_key", "version"}, {"asset_id"}, {"job_id", "state"})
    elif model.lower() in {"events.eventcommandreceipt", "payments.eventpayoutcommandreceipt"}:
        from tests.census.adapters import d02_event_results as events
        if model.lower().startswith("events.") and events.assert_projection(stored, data):
            return
        if "kind" in stored:
            shapes = ({"id", "kind", "status"},)
            internal = {"kind", "status", "input_sha256"}
        else:
            shapes = ({"id", "version"}, {"asset_id", "state"})
    else:
        raise UnsupportedAdapter(f"{model}: unreviewed stored-result protocol")
    required = next((shape for shape in shapes if shape <= stored.keys()), None)
    if required is None:
        raise UnsupportedAdapter(f"{model}: missing required result identity")
    if "status" in required:
        assert stored["status"] == status, (stored, status)
    identity = required & {"id", "asset_id", "job_id", "field_key", "version"}
    assert identity and all(stored[key] is not None and stored[key] != "" for key in identity), (model, stored)
    keys = stored.keys() - internal
    assert keys and keys <= data.keys(), (model, keys, data.keys())
    assert {key: stored[key] for key in keys} == {key: data[key] for key in keys}


@dataclass(frozen=True)
class KeyedReceiptContract:
    model: str
    key_field: str
    conflict_status: int
    conflict_code: str
    source: str
    changed_field: str = "expected_version"
    # The stored request fact the refusal guard compares (review R1 finding 1).
    stored_field: str = "request_sha256"

    def receipts(self, operation_id):
        from django.apps import apps
        model = apps.get_model(self.model)
        return model._base_manager.filter(**{self.key_field: operation_id})

    def assert_result(self, receipt, data, status, world):
        """The receipt is the CALLER's, its stored fact was written, its result matches.

        A row selected by its key alone proves nothing (review R1 finding 1): a
        globally keyed receipt would replay another actor's result. Bind every
        actor/event/tenant column the model has to the acting world, require the
        compared stored fact, and the stored identity to equal the response's.
        """
        from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter
        stored = getattr(receipt, self.stored_field)
        assert stored is not None and stored != "", (self.stored_field, stored)
        if "sha256" in self.stored_field:
            assert isinstance(stored, str) and re.fullmatch(r"[0-9a-f]{64}", stored), (self.stored_field, stored)
        names = {field.attname for field in receipt._meta.concrete_fields}
        expected = {name: world.actor.pk for name in ("actor_id", "user_id", "member_id") if name in names}
        if "makerspace_id" in names:
            expected["makerspace_id"] = world.space.pk
        if "event_id" in names:
            expected["event_id"] = world.objects["event"].pk
        if "organization_id" in names:
            if "organization" not in world.objects:
                raise UnsupportedAdapter(f"{self.model}: receipt organization binding needs a world organization")
            expected["organization_id"] = world.objects["organization"].pk
        if self.model.lower() == "payments.payoutexportbatch":
            from tests.census.adapters import d02_keyed_payout as payout
            return payout.assert_batch_replay(receipt, data, status, world)
        if self.model.lower() == "payments.eventpayoutentry":
            from tests.census.adapters import d02_keyed_payout as payout
            return payout.assert_entry_replay(receipt, data, status, world)
        if self.model.lower() == "events.eventpresentationcommand":
            from tests.census.adapters.d02_event_results import assert_presentation
            return assert_presentation(receipt, data, world)
        assert expected, f"{self.model}: receipt has no actor/tenant binding column"
        assert {name: getattr(receipt, name) for name in expected} == expected
        if self.model.lower() == "organizations.organizationleavereceipt":
            # member_leave.py returns this exact projection from the bound receipt.
            assert status == 200
            assert data == {"organization_id": receipt.organization_id, "state": "left", "allowed_actions": []}
            return
        if self.model.lower() in {"events.badgeprintjob", "events.certificateissuebatch"}:
            from tests.census.adapters.d02_event_results import assert_job_row
            return assert_job_row(receipt, data)
        stored_result = next((getattr(receipt, name) for name in RESULT_FIELDS if name in names), None)
        assert_reference(self.model, stored_result, data, status)


def _model_label(source, module, function, node, local):
    """Resolve the queried model: a model class symbol or apps.get_model(app, name)."""
    base = dotted(node)
    if not base:
        return None
    for assign in ast.walk(function):
        if (isinstance(assign, ast.Assign) and len(assign.targets) == 1
                and isinstance(assign.targets[0], ast.Name) and assign.targets[0].id == base
                and isinstance(assign.value, ast.Call) and dotted(assign.value.func).endswith("get_model")
                and len(assign.value.args) == 2
                and all(isinstance(arg, ast.Constant) for arg in assign.value.args)):
            return assign.value.args[0].value + "." + assign.value.args[1].value
    target = source.resolve(module, base, local)
    node = source.symbols.get(target)
    if not isinstance(node, ast.ClassDef):
        return None
    parts = source.module_for(target).split(".")
    if len(parts) < 2 or parts[0] != "apps":
        return None
    # Django app labels in this repo are the first package under apps/.
    return parts[1] + "." + node.name


def _lookups(source, module, function, local):
    found = {}
    for assign in ast.walk(function):
        if not isinstance(assign, ast.Assign) or len(assign.targets) != 1 or not isinstance(assign.targets[0], ast.Name):
            continue
        for call in (item for item in ast.walk(assign.value) if isinstance(item, ast.Call)):
            if not isinstance(call.func, ast.Attribute) or call.func.attr not in {"filter", "get"}:
                continue
            manager = call.func.value
            while isinstance(manager, ast.Call) and isinstance(manager.func, ast.Attribute):
                manager = manager.func.value  # .objects.select_for_update().filter(...)
            if not (isinstance(manager, ast.Attribute) and manager.attr in {"objects", "_base_manager"}):
                continue
            keys = [kw.arg for kw in call.keywords if kw.arg in KEY_FIELDS]
            if len(keys) != 1:
                continue
            label = _model_label(source, module, function, manager.value, local)
            if label:
                found[assign.targets[0].id] = (label, keys[0])
    return found


def _status_of(source, module, call, local, depth=0):
    for kw in call.keywords:
        if kw.arg == "status":
            return kw.value.value if isinstance(kw.value, ast.Constant) else None
    target = source.resolve(module, dotted(call.func), local)
    node = source.symbols.get(target)
    if depth > 3 or node is None:
        return None
    owner = source.module_for(target)
    if isinstance(node, ast.FunctionDef):
        defaults = dict(zip((arg.arg for arg in node.args.kwonlyargs), node.args.kw_defaults))
        if isinstance(defaults.get("status"), ast.Constant):
            return defaults["status"].value
        inner = [item.exc for item in ast.walk(node) if isinstance(item, ast.Raise) and isinstance(item.exc, ast.Call)]
        statuses = {_status_of(source, owner, item, imports(node, owner), depth + 1) for item in inner}
        return statuses.pop() if len(statuses) == 1 else None
    if isinstance(node, ast.ClassDef):
        for parent in source.bases(target):
            for child in source.symbols[parent].body:
                if isinstance(child, ast.FunctionDef) and child.name == "__init__":
                    positional = [arg.arg for arg in child.args.args[1:]]
                    if "status" in positional and len(call.args) > positional.index("status"):
                        value = call.args[positional.index("status")]
                        return value.value if isinstance(value, ast.Constant) else None
                    defaults = dict(zip((arg.arg for arg in child.args.kwonlyargs), child.args.kw_defaults))
                    defaults.update(zip(positional[len(positional) - len(child.args.defaults):], child.args.defaults))
                    if isinstance(defaults.get("status"), ast.Constant):
                        return defaults["status"].value
                if (isinstance(child, ast.Assign) and isinstance(child.value, ast.Constant)
                        and any(isinstance(t, ast.Name) and t.id == "status_code" for t in child.targets)):
                    return child.value.value
    return None


def _reads_digest(node, receipt):
    """The STORED request facts the refusal compares (a digest, or the whole stored
    intent such as expected_version) - never mere existence of the receipt."""
    return {item.attr for item in ast.walk(node)
            if isinstance(item, ast.Attribute) and isinstance(item.value, ast.Name) and item.value.id == receipt
            and (any(word in item.attr for word in DIGEST_WORDS) or item.attr in STORED_INTENT)}


def keyed_contract(source, module, function):
    local = imports(function, module)
    lookups = _lookups(source, module, function, local)
    if not lookups:
        return None
    contracts = set()
    for statement in ast.walk(function):
        calls = []
        if isinstance(statement, ast.If):
            # Only the guarded branch's own raise/fail statements, not nested Ifs' tests.
            for child in statement.body:
                if isinstance(child, ast.Raise) and isinstance(child.exc, ast.Call):
                    calls.append((statement.test, child.exc))
                elif isinstance(child, ast.Expr) and isinstance(child.value, ast.Call):
                    calls.append((statement.test, child.value))
        elif isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Call):
            calls = [(statement.value, statement.value)]
        for guard, call in calls:
            codes = [arg.value for arg in (*call.args, *(kw.value for kw in call.keywords if kw.arg == "code"))
                     if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and arg.value.endswith("conflict")]
            if len(codes) != 1:
                continue
            for receipt, (label, key_field) in lookups.items():
                stored = _reads_digest(guard, receipt)
                if len(stored) != 1:
                    continue
                if _status_of(source, module, call, local) == 409:
                    contracts.add(KeyedReceiptContract(label, key_field, 409, codes[0],
                                                       f"{source.paths[module]}:{call.lineno} (keyed receipt)",
                                                       stored_field=stored.pop()))
    return contracts.pop() if len(contracts) == 1 else None


PORT = "apps.events.submissions.boundary_adapter.ProgrammeReceipts"
RUNTIME = "apps.events.submissions.boundary_runtime"


def _defines(node, names):
    """A class body binding any of names (def, assignment or annotated assignment)."""
    for child in node.body:
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and child.name in names:
            return True
        targets = child.targets if isinstance(child, ast.Assign) else [child.target] if isinstance(child, ast.AnnAssign) else []
        if any(isinstance(target, ast.Name) and target.id in names for target in targets):
            return True
    return False


def port_receipt_contract(source, module, function):
    """Submissions reach their receipt through the installed boundary port.

    The call ``port.receipt(..., operation_id=..., digest=...)`` is dynamic, so
    the installed provider is proved from source instead: boundary_runtime.py
    installs ``ProgrammeBoundary(ProgrammeReceipts)`` and ProgrammeReceipts.receipt
    must keep the exact keyed lookup, digest conflict (409) and stored replay.
    """
    calls = [call for call in ast.walk(function) if isinstance(call, ast.Call)
             and isinstance(call.func, ast.Attribute) and call.func.attr == "receipt"
             and {"operation_id", "digest"} <= {kw.arg for kw in call.keywords}]
    if not calls or RUNTIME not in source.trees:
        return None
    runtime = ast.unparse(source.trees[RUNTIME])
    if "class ProgrammeBoundary(ProgrammeReceipts)" not in runtime or "install_boundary(_provider)" not in runtime:
        return None
    # Review R1 finding 9: the INSTALLED provider must inherit ProgrammeReceipts'
    # receipt/store_receipt; an override anywhere above it would be unproved.
    chain = source.bases(RUNTIME + ".ProgrammeBoundary")
    if PORT not in chain:
        return None
    inherited = set(source.bases(PORT))
    for key in chain:
        if key not in inherited and _defines(source.symbols[key], {"receipt", "store_receipt"}):
            return None
    adapter = ast.unparse(source.symbols[PORT])
    required = ("apps.get_model('events', 'EventCommandReceipt')", "operation_uuid=operation_id",
                "if row.request_sha256 != digest:", "raise SubmissionError('idempotency_conflict', 409)",
                "return dict(row.response_reference)", "self.model().objects.create(")
    if not all(fragment in adapter for fragment in required):
        return None
    return KeyedReceiptContract("events.EventCommandReceipt", "operation_uuid", 409, "idempotency_conflict",
                                f"{source.paths[module]}:{calls[0].lineno} (submissions port receipt)")
