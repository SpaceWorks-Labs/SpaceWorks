"""Full-response event receipt protocols (decisions 573/576).

Unlike contributions' model/id reference, these writers freeze the whole JSON
response. Require the implementing digest, conflict, replay and creation branches;
an EventCommandReceipt model name alone never certifies an oracle.
"""
import ast
from dataclasses import dataclass


@dataclass(frozen=True)
class EventResponseContract:
    source: str
    conflict_status: int = 409
    conflict_code: str = "idempotency_conflict"
    changed_field: str = "expected_version"

    def receipts(self, operation_id):
        from apps.events.models_commands import EventCommandReceipt
        return EventCommandReceipt.objects.filter(operation_uuid=operation_id)

    def assert_result(self, receipt, data, status, world):
        assert (receipt.event_id, receipt.actor_id) == (world.objects["event"].pk, world.actor.pk)
        stored = receipt.response_reference
        if stored == data:
            return
        from tests.census.adapters.d02_event_results import assert_projection
        if assert_projection(stored, data):  # e.g. save_form freezes a revision reference, not the schema
            return
        # Broadcast commands (broadcast_preview/_schedule/_draft) freeze a REFERENCE ({campaign_id|preview_id,
        # state, version}); the view answers the campaign or preview built from that row (round 8).
        ident = {"campaign_id", "preview_id"} & stored.keys()
        assert len(ident) == 1 and stored.keys() <= {"campaign_id", "preview_id", "state", "version"}, (stored, data)
        assert data["id"] == stored[ident.pop()], (stored, data)
        for key in ("state", "version"):
            if key in stored and key in data:
                assert stored[key] == data[key], (stored, data)


def event_response_contract(source, module, function):
    key = module, function.name
    predicates = {
        ("apps.events.programme.commands", "_command_receipt"): (
            "digest = fingerprint({'command': command, 'payload': payload})",
            "operation_uuid=operation_id", "receipt.request_sha256 != digest",
            "raise _idempotency_conflict()", "return dict(receipt.response_reference)",
            "response_reference=response", "return response"),
        ("apps.events.judging.boundary", "command"): (
            "hashed = digest({'path': path, 'body': data})", "operation_uuid=operation",
            "prior.request_sha256 != hashed", "raise ProgrammeError('idempotency_conflict'",
            "return prior.response_reference", "response_reference=response", "return response"),
    }
    required = predicates.get(key)
    if required is None or not all(value in ast.unparse(function) for value in required):
        return None
    if key[0] == "apps.events.programme.commands":
        refusal = ast.unparse(source.symbols[module + "._idempotency_conflict"])
        assert "ProgrammeConflict('idempotency_conflict'" in refusal, "ProgrammeConflict contract changed"
        error = source.symbols[module + ".ProgrammeConflict"]
        statuses = [node.value.value for node in error.body if isinstance(node, ast.Assign)
                    and any(isinstance(target, ast.Name) and target.id == "status_code" for target in node.targets)
                    and isinstance(node.value, ast.Constant)]
        assert statuses == [409], "ProgrammeConflict contract changed"
    else:
        error = source.symbols["apps.events.judging.errors.ProgrammeError"]
        init = next(node for node in error.body if isinstance(node, ast.FunctionDef) and node.name == "__init__")
        defaults = dict(zip((arg.arg for arg in init.args.kwonlyargs), init.args.kw_defaults))
        assert isinstance(defaults.get("status"), ast.Constant) and defaults["status"].value == 409
    return EventResponseContract(f"{source.paths[module]}:{function.lineno} (full JSON event receipt)")
