"""One reusable request factory; building an input never certifies a route's D10 coverage.

No handler, permission, scoping, service, quantity or authentication gate is patched.
The synthetic request is only serializer context; send() uses the real APIClient.
"""
from dataclasses import dataclass
from types import SimpleNamespace
from urllib.parse import urlsplit

from django.urls import resolve
from rest_framework.exceptions import ValidationError

from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter as AdapterGap, body_for
from tests.census.adapters.d09_schema import schema_view
from tests.census.input_inventory_census_D09 import Operation, instantiate
from tests.census.inventory_census_D01 import handler_serializers


@dataclass
class PreparedRequest:
    world: object
    method: str
    url: str
    body: object
    serializer: object

    @property
    def input_kind(self):
        return "no_input" if self.body is None else "fields"

    def send(self):
        sender = getattr(self.world.client, self.method.lower())
        if self.body is None:
            # APIClient.post(data=None) still renders an empty multipart object.
            return self.world.client.generic(self.method, self.url, data=b"")
        return sender(self.url, self.body, format="json")


def seeded_world(native=False):
    """Real staff MFA/browser or fixed-tenant device grant, enabled tenant and objects.

    Reuse the reviewed shared fixture instead of inventing another auth shortcut.
    Domain callers can extend objects or supply an existing equivalent world.
    """
    from tests.modules.switch_matrix_object_helpers import object_world
    from tests.return_helpers import make_product

    space, client, objects = object_world(native)
    objects["product"] = make_product(space)
    return SimpleNamespace(space=space, client=client, actor=objects["batch"].created_by,
                           objects=objects, native=native)


def input_serializer(view, callback, method, url, name):
    getter = getattr(view, "get_serializer_class", None)
    if callable(getter):
        try:
            serializer = getter()
        except (AssertionError, AttributeError, NotImplementedError) as error:
            raise AdapterGap(f"{method} {url}: runtime serializer lookup failed: {error}") from error
        if serializer is not None:
            return serializer
    serializer = getattr(view, "serializer_class", None)
    if serializer is not None:
        return serializer
    operation = Operation(url, method, type(view).__module__ + "." + type(view).__qualname__, callback, name)
    candidates = handler_serializers(operation)
    if not candidates:
        _schema_view, inspector = schema_view(operation, actor=view.request.user, kwargs=view.kwargs)
        from tests.census.input_inventory_census_D09 import schema_variants
        candidates = schema_variants(inspector.get_request_serializer())
    if len(candidates) != 1:
        raise AdapterGap(f"{operation.key}: {len(candidates)} input variants need explicit selection")
    return candidates[0]


def prepare(world, url, method="POST", *, values=None):
    """Resolve the exact mount and validate the entire generated body (partial=False).

    `values` are domain facts, including optional XOR inputs; they are never accepted
    without the route's complete field/object validators. A gap raises AdapterGap,
    never skip/xfail. Decision 581's explicitly bodyless/empty-schema operations
    are classified as no_input and dispatched without a JSON body; their state
    assertions remain the caller's responsibility. Missing schemas remain gaps.
    """
    method = method.upper()
    match = resolve(urlsplit(url).path)
    callback = match.func
    cls = getattr(callback, "cls", None)
    if cls is None:
        raise AdapterGap(f"{method} {url}: non-DRF protocol/form needs its own adapter")
    operation = Operation(url, method, cls.__module__ + "." + cls.__qualname__, callback, match.view_name)
    view, inspector = schema_view(operation, actor=world.actor, kwargs=match.kwargs)
    view.swagger_fake_view = False  # Runtime serializer selection uses the actual fixture context.
    # Reuse D07's explicit request=None detection and method annotation priority.
    # It falls back to input_serializer; an absent schema is never inferred empty.
    from tests.census.adapters.d07_inputs import input_schema
    schema = input_schema(operation, view, inspector, url)
    if schema is None:
        if values:
            raise AdapterGap(f"{method} {url}: declared bodyless command received input")
        return PreparedRequest(world, method, url, None, None)
    context = {"request": view.request, "view": view, "format": None}
    serializer = instantiate(schema, context=context)
    fields = getattr(serializer, "fields", None)
    empty = fields is not None and not any(not field.read_only for field in fields.values())
    if empty and values:
        raise AdapterGap(f"{method} {url}: empty input schema received input")
    # Reuse the concurrently added D06 generic sampler; do not fork field rules.
    # D10 adds runtime/APIView serializer discovery and retains full validation.
    body = body_for(serializer, world, overrides=values)
    validator = instantiate(schema, data=body, context=context, partial=False)
    try:
        validator.is_valid(raise_exception=True)
    except ValidationError as error:
        raise AdapterGap(f"{method} {url}: domain values required: {error.get_codes()}") from error
    if empty:
        body = None
    return PreparedRequest(world, method, url, body, validator)
