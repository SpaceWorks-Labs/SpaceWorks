"""Method-bound schema inspection shared by D01 discovery and request preparation.

APIView.action is sometimes a domain command ("approve", "recuse", etc.), not
a Python handler name. Only a ViewSet's callback.actions maps HTTP to handlers.
Keep the inspector alive and read annotations from the actual mounted method.
"""
import inspect

from drf_spectacular.drainage import get_override
from rest_framework.schemas.inspectors import DefaultSchema
from rest_framework.settings import api_settings
from rest_framework.test import APIRequestFactory

from tests.census.input_inventory_census_D09 import schema_variants


def schema_view(operation, *, actor=None, kwargs=None):
    callback = operation.callback
    cls = getattr(callback, "cls", None)
    if cls is None:
        raise ValueError("Django form/protocol needs an input adapter: " + operation.key)
    view = cls(**getattr(callback, "initkwargs", {}))
    view.args, view.kwargs = (), dict(kwargs or {})
    view.format_kwarg, view.swagger_fake_view = None, True
    actions = getattr(callback, "actions", {})
    if actions:
        view.action_map = actions
    raw = APIRequestFactory().generic(operation.method, operation.path)
    view.request = view.initialize_request(raw)
    if actor is not None:
        view.request.user = actor  # Inspection context; HTTP uses actual credentials.
    handler = getattr(view, actions.get(operation.method.lower(), operation.method.lower()))
    declared = inspect.getattr_static(cls, "schema", None)
    annotation = get_override(handler, "schema") or getattr(handler, "kwargs", {}).get("schema")
    if annotation is not None:
        inspector = annotation()
    elif declared is None or isinstance(declared, DefaultSchema):
        inspector = api_settings.DEFAULT_SCHEMA_CLASS()
    else:
        inspector = type(declared)()
    inspector.view = view
    inspector.method, inspector.path = operation.method, operation.path
    view.schema = inspector
    return view, inspector


def request_schemas(operation, *, prepared=None):
    if not hasattr(operation.callback, "cls"):
        return (), "non_drf"
    view, inspector = prepared if prepared is not None else schema_view(operation)
    declared = inspector.get_request_serializer()
    variants = schema_variants(declared)
    from tests.census.inventory_census_D01 import handler_serializers
    from tests.census.adapters.d01_classification import has_fields, request_reads
    handlers = handler_serializers(operation)
    action = getattr(operation.callback, "actions", {}).get(
        operation.method.lower(), operation.method.lower())
    handler = getattr(view, action)
    # A GenericAPIView serializer is often OUTPUT on DELETE. The mounted method
    # and explicit request annotation own input, not that class attribute.
    annotation = get_override(handler, "schema") or getattr(handler, "kwargs", {}).get("schema")
    explicit_none = False
    explicit_request = False
    if annotation is not None:
        method = annotation.__dict__.get("get_request_serializer")
        closed = inspect.getclosurevars(method).nonlocals if inspect.isfunction(method) else {}
        explicit_none = "request" in closed and closed["request"] is None
        from rest_framework.fields import empty
        explicit_request = "request" in closed and closed["request"] is not empty
    reads = request_reads(getattr(handler, "__func__", handler), view_cls=type(view))
    from rest_framework.mixins import DestroyModelMixin
    if (operation.method == "DELETE" and getattr(getattr(view, "destroy", None), "__func__", None)
            is DestroyModelMixin.destroy):
        # Inherited get_object reaches tenant querysets and destruction hooks
        # without forwarding request as a positional parameter.
        for name in ("get_queryset", "get_object", "perform_destroy"):
            hook = getattr(view, name)
            reads |= request_reads(getattr(hook, "__func__", hook),
                                   request_parameter=False, view_cls=type(view))
    if explicit_none and not any(has_fields(value) for value in handlers):
        # Source drift is checked too: an annotation cannot conceal a raw body.
        if not reads:
            return (), "no_input"
    if not explicit_request and not handlers and not reads:
        return (), "no_input"
    if explicit_request and variants:
        # Keep real input constructors which differ from the documented request;
        # never add an unrelated class getter merely used for the response.
        from rest_framework import serializers
        kinds = {type(value.child) if isinstance(value, serializers.ListSerializer)
                 else value if isinstance(value, type) else type(value) for value in variants}
        variants += tuple(value for value in handlers if value not in kinds)
        return variants, None
    if handlers:
        return handlers, None
    if callable(getattr(view, "get_serializer_class", None)) and not explicit_none:
        try:
            runtime = schema_variants(view.get_serializer_class())
        except AssertionError:
            # GenericAPIView can construct its input explicitly in the handler
            # (EvidenceUploadUrlView), without defining serializer_class.
            if not handlers:
                raise
            runtime = ()
        # spectacular documents GenericAPIView input as get_serializer(): an
        # INSTANCE of exactly get_serializer_class(). That is the same contract,
        # not a second variant needing its own fixture (CategoryDetailView PATCH).
        # Keep the CLASS: the instance carries the inspection request/view context.
        variants = tuple(next((item for item in runtime if isinstance(item, type) and type(value) is item), value)
                         for value in variants)
        variants += tuple(item for item in runtime if item not in variants)
    if explicit_none:
        variants = ()  # A stale request=None with actual reads stays a gap.
    variants += tuple(item for item in handlers if item not in variants)
    return variants, None if variants else "no_schema"


def input_serializer(view, callback, method, url, name):
    """Use the same selected request contract for preparation and enrollment."""
    from tests.census.input_inventory_census_D09 import Operation
    from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter

    operation = Operation(url, method, type(view).__module__ + "." + type(view).__qualname__, callback, name)
    variants, gap = request_schemas(operation, prepared=(view, view.schema))
    if gap is not None or len(variants) != 1:
        raise UnsupportedAdapter(f"{operation.key}: input selection needs a fixture: {gap}, {len(variants)} variants")
    return variants[0]


def same_schema(left, right):
    """ListSerializer's common class is not an identity for its child contract."""
    if left is right:
        return True
    if isinstance(left, type) and isinstance(right, type):
        return left is right
    return False  # Distinct annotated instances prepare their own exact peers.
