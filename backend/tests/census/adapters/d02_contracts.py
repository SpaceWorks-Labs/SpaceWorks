"""Conservative code-derived receipt oracles, never learned from HTTP responses.

Recognize a stored-result replay branch and its explicit typed conflict. Other
protocols remain named gaps; a serializer alone cannot establish replay semantics.
"""
import ast
import re
from collections import deque
from dataclasses import dataclass
from functools import lru_cache
from importlib import import_module

from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter
from tests.census.source_census_D02 import dotted, imports, index


@dataclass(frozen=True)
class ReceiptContract:
    model: str
    conflict_status: int
    conflict_code: str
    source: str
    changed_field: str

    def receipts(self, operation_id):
        module, _, name = self.model.rpartition(".")
        model = getattr(import_module(module), name)
        return model._base_manager.filter(operation_id=operation_id)

    def assert_result(self, receipt, data, status, world):
        assert receipt.result == data


@dataclass(frozen=True)
class PosSaleContract:
    source: str
    conflict_status: int = 409
    conflict_code: str = "idempotency_key_reused"
    changed_field: str = "reference"

    def receipts(self, operation_id):
        from apps.shop.models import ShopOrder
        return ShopOrder.objects.filter(idempotency_key=operation_id)

    def assert_result(self, receipt, data, status, world):
        # orders_core.py:47-53 persists the cashier, channel, key and fingerprint on the sale.
        # views_staff_pos.py:83 serializes that same row, including its ID and collected status.
        assert (receipt.makerspace_id, receipt.created_by_id, receipt.channel) == (world.space.pk, world.actor.pk, "pos")
        assert re.fullmatch(r"[0-9a-f]{64}", receipt.request_fingerprint)
        assert (status, data["id"], data["channel"], data["status"], receipt.status) == (
            201, receipt.pk, "pos", "collected", "collected")


def _pos_sale_receipt(source, module, function):
    if (module, function.name) != ("apps.shop.services_pos", "pos_sale"):
        return None
    # services_pos.py:87-99 hashes the intent and reuses the keyed order before selling stock.
    # checkout.py:106-126 checks the tenant, cashier, channel and fingerprint. errors.py:21 maps the refusal to 409.
    checkout = "apps.shop.checkout"
    lookup = source.symbols.get(checkout + "._prior_order")
    statuses = source.symbols.get("apps.shop.errors.STATUS")
    if lookup is None or not isinstance(statuses, ast.Dict):
        return None
    writer = ast.unparse(function)
    writer_facts = ("hashlib.sha256(json.dumps(intent).encode())", "pos_actor=actor, pos_fingerprint=fingerprint",
                    "return prior[0]", "idempotency_key=key, request_fingerprint=fingerprint")
    if not all(fact in writer for fact in writer_facts):
        return None
    prior = ast.unparse(lookup)
    lookup_facts = ("ShopOrder.objects.filter(makerspace=space, idempotency_key=key)",
                    "prior.channel == ShopOrder.Channel.POS", "prior.created_by_id == pos_actor.pk",
                    "prior.request_fingerprint == pos_fingerprint", "raise ShopRefused('idempotency_key_reused'",
                    "return (prior, order_payment(prior))")
    if not all(fact in prior for fact in lookup_facts) or ast.literal_eval(statuses).get("idempotency_key_reused") != 409:
        return None
    return PosSaleContract(f"{source.paths[module]}:{function.lineno}; {source.paths[checkout]}:{lookup.lineno}")


def _status(source, exception):
    for parent in source.bases(exception):
        for node in source.symbols[parent].body:
            if isinstance(node, ast.Assign) and any(
                    isinstance(target, ast.Name) and target.id == "status_code" for target in node.targets):
                if isinstance(node.value, ast.Constant):
                    return node.value.value
    return None


def _receipt(source, module, function):
    local = imports(function, module)
    nodes = tuple(ast.walk(function))
    for assignment in nodes:
        if not isinstance(assignment, ast.Assign) or len(assignment.targets) != 1:
            continue
        target = assignment.targets[0]
        if not isinstance(target, ast.Name):
            continue
        filters = [call for call in ast.walk(assignment.value) if isinstance(call, ast.Call)
                   and dotted(call.func).endswith(".objects.filter")
                   and any(kw.arg == "operation_id" and isinstance(kw.value, ast.Name)
                           and kw.value.id == "operation_id" for kw in call.keywords)]
        if len(filters) != 1:
            continue
        model_name = dotted(filters[0].func).removesuffix(".objects.filter")
        model = source.resolve(module, model_name, local)
        creates = [call for call in nodes if isinstance(call, ast.Call)
                   and dotted(call.func) == model_name + ".objects.create"
                   and {"operation_id", "result"} <= {kw.arg for kw in call.keywords}]
        if len(creates) != 1:
            continue
        for branch in nodes:
            if not isinstance(branch, ast.If) or not isinstance(branch.test, ast.Name) or branch.test.id != target.id:
                continue
            children = [item for statement in branch.body for item in ast.walk(statement)]
            if not any(isinstance(item, ast.Return) and dotted(item.value) == target.id + ".result"
                       for item in children):
                continue
            for item in children:
                if not isinstance(item, ast.Raise) or not isinstance(item.exc, ast.Call):
                    continue
                code = next((kw.value.value for kw in item.exc.keywords if kw.arg == "code"
                             and isinstance(kw.value, ast.Constant)), None)
                exception = source.resolve(module, dotted(item.exc.func), local)
                status = _status(source, exception)
                # This version witnesses expected_version, whose inclusion in the
                # stored request digest is visible before the receipt branch.
                digest = [node for node in nodes if isinstance(node, ast.Assign)
                          and node.lineno < branch.lineno and "sha256" in ast.unparse(node.value)
                          and any(isinstance(child, ast.Name) and child.id == "expected_version"
                                  for child in ast.walk(node.value))]
                compares = any(isinstance(child, ast.Attribute) and child.attr == "request_sha256"
                               for child in children)
                if isinstance(code, str) and status == 409 and digest and compares:
                    path = source.paths[module]
                    return ReceiptContract(model, status, code, f"{path}:{branch.lineno}", "expected_version")
    return None


def _is_super(call):
    return (isinstance(call.func, ast.Attribute) and isinstance(call.func.value, ast.Call)
            and isinstance(call.func.value.func, ast.Name) and call.func.value.func.id == "super")


def _super_handler(source, owner, module, function, name):
    """super().<name>: the next class in the owner's MRO after the defining class."""
    chain = source.bases(owner)
    defining = next((key for key in chain if source.module_for(key) == module
                     and function in source.symbols[key].body), None)
    for key in chain[chain.index(defining) + 1:] if defining in chain else ():
        for child in source.symbols[key].body:
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and child.name == name:
                return source.module_for(key), child
    return None, None


def _class_attribute(source, owner, name):
    """A class-level `name = staticmethod(target)` or `name = target` binding."""
    for key in source.bases(owner):
        module = source.module_for(key)
        for child in source.symbols[key].body:
            if not (isinstance(child, ast.Assign) and any(
                    isinstance(item, ast.Name) and item.id == name for item in child.targets)):
                continue
            value = child.value
            if isinstance(value, ast.Call) and dotted(value.func) == "staticmethod" and value.args:
                value = value.args[0]
            target = source.resolve(module, dotted(value))
            node = source.symbols.get(target)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                return source.module_for(target), node
            return None, None
    return None, None


@lru_cache(maxsize=None)
def receipt_contract(owner, method):
    """Follow only statically resolved calls, preserving ambiguity as a gap."""
    from tests.census.adapters.d02_bodyless import BodylessContract, REASONS
    if owner + ":" + method in REASONS:
        return BodylessContract()
    source = index()
    module, handler = source.handler(owner, method.lower())
    if handler is None:
        raise UnsupportedAdapter(f"{owner}:{method}: no indexed handler")
    pending, visited, found, keyed = deque([(module, handler, 0)]), set(), set(), []
    while pending:
        module, function, depth = pending.popleft()
        identity = module, function.lineno
        if identity in visited:
            continue
        visited.add(identity)
        from tests.census.adapters.d02_references import reference_contract
        from tests.census.adapters.d02_event_receipts import event_response_contract
        contract = (_receipt(source, module, function) or reference_contract(source, module, function)
                    or event_response_contract(source, module, function) or _pos_sale_receipt(source, module, function))
        if contract:
            found.add(contract)
            continue
        from tests.census.adapters.d02_keyed import keyed_contract, port_receipt_contract
        generic = keyed_contract(source, module, function) or port_receipt_contract(source, module, function)
        if generic:
            # A recognised specific protocol always wins; generic shapes are a
            # fallback and the shallowest unique one is the command's own receipt.
            keyed.append((depth, generic))
            continue
        if depth == 8:
            continue
        local = imports(function, module)
        # Decorators describe schemas, not executed service calls.
        for statement in function.body:
            for call in (node for node in ast.walk(statement) if isinstance(node, ast.Call)):
                name = dotted(call.func)
                target = source.resolve(module, name, local)
                node = source.symbols.get(target)
                if name.startswith("self."):
                    target_module, node = source.handler(owner, name.removeprefix("self."))
                    if node is None:
                        # Declarative dispatch: `service = staticmethod(x.delete)`.
                        target_module, node = _class_attribute(source, owner, name.removeprefix("self."))
                elif _is_super(call):
                    target_module, node = _super_handler(source, owner, module, function, call.func.attr)
                else:
                    target_module = source.module_for(target) if node is not None else None
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    pending.append((target_module, node, depth + 1))
    if not found and keyed:
        shallow = {contract for depth, contract in keyed if depth == min(row[0] for row in keyed)}
        if len(shallow) == 1:
            return shallow.pop()
    if len(found) != 1:
        raise UnsupportedAdapter(f"{owner}:{method}: {len(found)} unambiguous stored-result/digest contracts; need a cited oracle")
    return found.pop()


def success_status(request):
    """Read the declaration, resolving only cited deterministic input branches."""
    view = request.prepared.serializer.context["view"]
    responses = view.schema.get_response_serializers()
    if not isinstance(responses, dict):
        raise UnsupportedAdapter("No explicit success status in the route response contract")
    statuses = {key[0] if isinstance(key, tuple) else key for key in responses}
    successes = {code for code in statuses if isinstance(code, int) and 200 <= code < 300}
    if len(successes) > 1:
        # views_application uses save_application's `201 if created else 200`;
        # this world constructs an existing draft, never learns status from HTTP.
        from apps.events.hackathons.views_application import ApplicationView, ApplicationSubmitView
        from apps.events.staged_forms.views_admin import StageActivateView
        if isinstance(view, (ApplicationView, ApplicationSubmitView)):
            assert request.body["expected_version"] > 0
            assert 200 in successes
            return 200
        if isinstance(view, StageActivateView):
            status = 200 if request.body["preview"] else 202
            assert status in successes
            return status
        from apps.event_reimbursements.views_admin import ProgrammeView
        from apps.events.submissions.views_uploads import AssetCommandView
        from apps.events.views_broadcasts import EventBroadcastListView
        world = request.prepared.world
        if isinstance(view, AssetCommandView):  # views_uploads.py: `202 if self.action == "complete" else 200`
            status = 202 if view.action == "complete" else 200
            assert status in successes
            return status
        if isinstance(view, ProgrammeView):  # views_admin.py: `201 if value["created"] else 200`
            from apps.event_reimbursements.config_models import ReimbursementProgramme
            status = 200 if ReimbursementProgramme.objects.filter(event=world.objects["event"]).exists() else 201
            assert status in successes
            return status
        if isinstance(view, EventBroadcastListView):  # 200 reopens the author's own v2 draft, else 201
            from apps.events.programme.broadcast_draft import own_draft
            reopens = request.body.get("render_schema_version") == 2 and own_draft(
                world.objects["event"], world.actor) is not None
            status = 200 if reopens else 201
            assert status in successes
            return status
    if len(successes) != 1:
        raise UnsupportedAdapter(f"Ambiguous success statuses: {sorted(successes)}")
    return successes.pop()
