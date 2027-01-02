"""Shared row-reference receipt oracle, justified by decisions 573/576.

Contributions.commands.run freezes a model/id/status reference rather than the
whole response. Recognize that exact source contract, then assert its real ORM
receipt and HTTP replay. The baseline is never allowed to be a refusal.
"""
import ast
from dataclasses import dataclass


@dataclass(frozen=True)
class ReferenceContract:
    source: str
    conflict_status: int = 409
    conflict_code: str = "idempotency_conflict"
    changed_field: str = "expected_version"

    def receipts(self, operation_id):
        from apps.events.models_commands import EventCommandReceipt
        return EventCommandReceipt.objects.filter(operation_uuid=operation_id)

    def assert_result(self, receipt, data, status, world):
        from django.apps import apps
        reference = receipt.response_reference
        assert set(reference) == {"model", "id", "status"}
        assert (receipt.event_id, receipt.actor_id) == (world.objects["event"].pk, world.actor.pk)
        assert reference["status"] == status
        row = apps.get_model(reference["model"]).objects.get(pk=reference["id"], event_id=receipt.event_id)
        assert data["id"] == row.pk
        if "version" in data:
            assert data["version"] == row.version


def reference_contract(source, module, function):
    if (module, function.name) != ("apps.events.contributions.commands", "run"):
        return None
    text = ast.unparse(function)
    # Fail closed if this receipt protocol changes. These are implementing
    # contract predicates, not assertions learned from a failing HTTP response.
    required = ("operation_uuid=operation_id", "receipt.request_sha256 != request_hash",
                "request_hash = digest({'action': action, 'payload': payload})",
                "ProgrammeError('idempotency_conflict'", "response_reference=",
                "'model': row._meta.label_lower", "'id': row.pk", "'status': status",
                "replayed=True", "replayed=False")
    if not all(fragment in text for fragment in required):
        return None
    # ProgrammeError's declared default must still be exactly 409.
    tree = source.trees["apps.events.contributions.errors"]
    error = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "ProgrammeError")
    init = next(node for node in error.body if isinstance(node, ast.FunctionDef) and node.name == "__init__")
    defaults = {arg.arg: value for arg, value in zip(init.args.kwonlyargs, init.args.kw_defaults)}
    status = defaults.get("status")
    if not isinstance(status, ast.Constant) or status.value != 409:
        return None
    return ReferenceContract(f"{source.paths[module]}:{function.lineno} (row-reference receipt)")
