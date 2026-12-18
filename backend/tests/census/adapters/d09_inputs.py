"""Decision 581: classify absence of input positively; never infer it from a gap.

Only explicit request=None, DRF's actual DestroyModelMixin handler, and concrete
serializers with zero writable fields establish body-field N/A. Missing schemas,
raw protocol bodies and Django forms remain named obligations. No HTTP coverage
or permission is granted by this classification.
"""
import ast
import inspect
import textwrap
from dataclasses import dataclass
from functools import lru_cache

from drf_spectacular.drainage import get_override
from rest_framework.mixins import DestroyModelMixin

from tests.census.adapters.d09_schema import schema_view
from tests.census.input_inventory_census_D09 import (
    input_fields, instantiate, request_schemas,
)


@dataclass(frozen=True)
class InputContract:
    kind: str
    reason: str
    schemas: tuple = ()
    fields: tuple = ()


def method_handler(operation, view):
    actions = getattr(operation.callback, "actions", {})
    return getattr(view, actions.get(operation.method.lower(), operation.method.lower()))


def declares_no_request(schema_type):
    """True when an extend_schema-built schema class closes over `request=None`."""
    method = getattr(schema_type, "get_request_serializer", None)
    closed = inspect.getclosurevars(method).nonlocals if inspect.isfunction(method) else {}
    return "request" in closed and closed["request"] is None


def explicit_no_request(handler, view=None):
    """request=None on the method, or (when the method has no annotation of its own) on the view class.

    A class-level `@extend_schema(request=None)` applies to every handler of an APIView, so it is read
    only for a handler without a method-level override; a method override is always authoritative.
    """
    return no_request_level(handler, view) is not None


def no_request_level(handler, view=None):
    """"method", "class" or None: where the request=None declaration lives."""
    annotation = get_override(handler, "schema") or getattr(handler, "kwargs", {}).get("schema")
    if annotation is not None:
        return "method" if declares_no_request(annotation) else None
    declared = inspect.getattr_static(type(view), "schema", None) if view is not None else None
    if declared is not None and not isinstance(declared, type) and declares_no_request(type(declared)):
        return "class"
    return None


def request_reads(handler):
    """Request attributes the handler reads that carry caller input (body, data, query ...)."""
    tree = ast.parse(textwrap.dedent(inspect.getsource(inspect.unwrap(handler))))
    names = {name for name in inspect.signature(handler).parameters if "request" in name}
    return {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute) and node.attr in {
        "data", "body", "POST", "FILES", "GET", "query_params"}
        and ((isinstance(node.value, ast.Name) and node.value.id in names)
             or (isinstance(node.value, ast.Attribute) and node.value.attr == "request"))}


def reads_input(handler):
    """A contradictory bodyless annotation is a schema defect, not an exemption."""
    return bool(request_reads(handler))


# Handlers whose ONLY caller input is a query string decoded by a named serializer. The census proves
# the premise on every classification: the AST shows nothing else is read and that the serializer is
# built from `request.query_params`, and the serializer itself is run on one valid and one invalid query.
QUERY_DECODERS = {
    ("PlatformLegalPageView", "delete"): ("LegalPageLanguageQuerySerializer", {"language": "en"},
                                          {"language": "NOT A TAG!"}),
    ("AccountProfileImageView", "delete"): ("ProfileImageClearQuerySerializer", {"project_id": "3"},
                                            {"project_id": "abc"}),
}


def query_decoder(operation, handler):
    """InputContract for a query-only handler listed in QUERY_DECODERS (own class or a base), else None."""
    cls = getattr(operation.callback, "cls", None)
    owner = next((klass for klass in (cls.__mro__ if cls else ())
                  if (klass.__name__, operation.method.lower()) in QUERY_DECODERS), None)
    if owner is None:
        return None
    name, valid, invalid = QUERY_DECODERS[(owner.__name__, operation.method.lower())]
    assert request_reads(handler) == {"query_params"}, (operation.key, "reads more than the query string")
    source = inspect.getsource(inspect.unwrap(handler))
    assert f"{name}(data=request.query_params)" in source, (operation.key, "query is not decoded by " + name)
    serializer = getattr(inspect.getmodule(owner), name)
    assert serializer(data=valid).is_valid() and not serializer(data=invalid).is_valid(), (operation.key, name)
    return InputContract("no_input", f"No body field: the only input is the query string, decoded by {name} "
                         "(a valid and an invalid query are executed on every classification).")


def empty_body_only(handler, variants):
    """True when the handler's only input read is `<ZeroFieldSerializer>(data=request.data)` and {} is valid.

    Every key is then either refused (a strict empty serializer) or dropped by it; no body key can reach
    a service, so the body carries no input field. Any other read of the request keeps the record open.
    """
    source = inspect.getsource(inspect.unwrap(handler))
    for variant in variants:
        cls = variant if isinstance(variant, type) else type(variant)
        if f"{cls.__name__}(data=request.data)" not in source or not cls(data={}).is_valid():
            return False
    return request_reads(handler) == {"data"}


# D07's `test_non_drf_write_methods_have_exact_protocol_responses` runs the REAL mounted callback for
# every one of these (all four write verbs, CSRF-valid, no domain write permitted) and asserts the exact
# status/headers/body. Control-host concealment is deliberately absent: it hides the mount from public
# peers and is not evidence that the authenticated form is decoded.
PROTOCOL_NO_INPUT = {
    "docs-root": "config.urls.docs_root returns one static page for every verb; no field is decoded",
    "oauth-consent": "apiclients.urls_tokens.authorize_redirect relays the query to the console consent screen verbatim for every verb; no field is decoded",
    "oauth-throttle": "apiclients.urls_tokens._protocol_view refuses at the address budget before the toolkit handler decodes anything",
    "method-rejected": "the mounted callback declares its methods; the wrapper answers 405 with the exact Allow before the view runs",
}


def reviewed_protocol_reason(operation):
    """A non-DRF write whose D07 protocol disposition proves no input is decoded, else None."""
    from tests.census.adapters.d07_protocols import protocol_cases
    for op, kind, _allowed in protocol_cases():
        if op.callback is operation.callback and op.method == operation.method and kind in PROTOCOL_NO_INPUT:
            return (PROTOCOL_NO_INPUT[kind] + " (proof: test_protocols_census_D07."
                    "test_non_drf_write_methods_have_exact_protocol_responses)")
    return None


def classify_input(operation):
    if operation.path.startswith("/control/"):
        return InputContract("form", "Django control forms require a session, CSRF and form adapter.")
    if not hasattr(operation.callback, "cls"):
        from tests.census.adapters.d09_non_drf import method_contract
        # A contract D09 can execute itself stays in the `protocols` bucket and keeps its own test.
        reason = None if method_contract(operation) is not None else reviewed_protocol_reason(operation)
        if reason is not None:
            return InputContract("no_input", reason)
        return InputContract("non_drf", "Use the enumerated Django method/response contract.")
    view, _inspector = schema_view(operation)
    handler = method_handler(operation, view)
    function = inspect.unwrap(getattr(handler, "__func__", handler))
    if function is DestroyModelMixin.destroy:
        return InputContract("no_input", "DRF DestroyModelMixin.destroy consumes the path object only.")
    from tests.census.adapters.d09_raw_body import is_raw_body
    if is_raw_body(operation):
        assert "body" in request_reads(handler), (operation.key, "raw-body webhook no longer reads request.body")
        return InputContract("raw_body", "Signed provider webhook: the input is the raw signed body "
                             "(see d09_raw_body; the OpenAPI raw-body schema is added at the contracts regen).")
    query = query_decoder(operation, handler)
    if query is not None:
        return query
    level = no_request_level(handler, view)
    if level == "method" or (level == "class" and not reads_input(handler)):
        if operation.bare_name == "admin-bookable-space-reactivate":
            from apps.bookings.serializers_admin_actions import EmptyActionSerializer

            assert empty_body_only(handler, (EmptyActionSerializer,))
            empty = EmptyActionSerializer(data={})
            assert empty.is_valid() and empty.validated_data == {}
            extra = EmptyActionSerializer(data={"extra": 1})
            assert not extra.is_valid() and extra.errors["extra"].code == "invalid"
            return InputContract("no_input", "The declared empty action refuses any body field.")
        assert not reads_input(handler), (operation.key, "request=None handler reads input")
        return InputContract("no_input", "OpenAPI annotation explicitly declares request=None"
                             + (" (class-level, no method override)." if level == "class" else "."))
    variants, gap = request_schemas(operation)
    if gap or not variants:
        from tests.census.adapters.d09_bodies import binary_chunk_contract, json_body_contract
        for contract in (binary_chunk_contract(operation, handler), json_body_contract(operation, handler)):
            if contract is not None:
                return contract
        from tests.census.adapters.d09_identity_only import only_identity
        if only_identity(handler, view):
            return InputContract("no_input", "No body field: the handler reads the request for identity only "
                                 "(user/auth/method/META/headers, proven by AST on every classification); the "
                                 "path object and the session are its whole input.")
        return InputContract("unresolved", "Missing schema is not evidence of no input: " + str(gap))
    fields = tuple((index, path) for index, variant in enumerate(variants)
                   for path, _field in input_fields(instantiate(variant)))
    if not fields:
        assert not reads_input(handler) or empty_body_only(handler, variants), (
            operation.key, "Empty input serializer but handler reads input")
        return InputContract("no_input", "All concrete request serializers have zero writable fields.",
                             variants, fields)
    return InputContract("fields", "Concrete writable request fields require the D09 corpus.", variants, fields)


@lru_cache(maxsize=1)
def classified_inventory():
    """Disjoint, exhaustive partition; unresolved identities cannot disappear."""
    from tests.census.adapters.d09_non_drf import method_contract, non_drf_operations
    from tests.census.input_inventory_census_D09 import operations

    live = {op.key: op for op in (*operations(), *non_drf_operations())}
    fields, bodyless, protocols, missing = [], [], [], {}
    for operation in sorted(live.values(), key=lambda op: op.key):
        try:
            contract = classify_input(operation)
            if contract.kind == "fields":
                fields.append(operation)
            elif contract.kind == "no_input":
                bodyless.append(operation)
            elif contract.kind in {"form", "non_drf"} and method_contract(operation) is not None:
                protocols.append(operation)
            else:
                missing[operation.key] = (contract.kind, contract.reason)
        except Exception as error:
            missing[operation.key] = (type(error).__name__, str(error))
    parts = [{op.key for op in group} for group in (fields, bodyless, protocols)] + [set(missing)]
    assert sum(map(len, parts)) == len(live)
    assert set().union(*parts) == set(live)
    return tuple(fields), tuple(bodyless), tuple(protocols), missing
