"""One serializer-derived request factory; unknown inputs remain explicit gaps.

Only seeded objects are eligible relation values. Validation, permissions, MFA,
tenant gates and the real HTTP handler are never replaced by this factory.
"""
import ast
import inspect
import textwrap
from dataclasses import dataclass, field
from decimal import Decimal
from functools import lru_cache
from uuid import uuid4

from django.urls import resolve
from django.utils import timezone
from rest_framework import serializers as drf
from rest_framework.test import APIRequestFactory


class UnsupportedAdapter(AssertionError):
    """A named prerequisite is missing; this is a harness gap, never an xfail."""


@dataclass
class World:
    space: object = None
    actor: object = None
    objects: dict = field(default_factory=dict)
    clients: dict = field(default_factory=dict)

    @classmethod
    def seed(cls):
        from tests.accounts.account_factories import make_staff
        from tests.census.inventory_census_D07 import clients_for
        from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
        from tests.return_helpers import make_product

        suffix = uuid4().hex[:10]
        space = live_space("census-factory-" + suffix, MODULE_KEYS)
        actor = make_staff(space, username="census-factory-" + suffix)
        # clients_for uses real browser and device JWTs. Enrol and stamp MFA
        # through the same test helper as the existing switch-matrix fixtures.
        from apps.accounts import mfa_policy
        from tests.accounts.mfa_helpers import enrolled
        row, _ = enrolled(actor)
        mfa_policy.stamp(actor, row)
        return cls(space, actor, {"product": make_product(space)}, clients_for(actor, space))


@lru_cache(maxsize=None)
def request_serializer(handler):
    """Read serializer construction with data= from the actual method body.

    Schema response serializers are deliberately not candidates. Ambiguous
    methods need an explicit serializer hint instead of a speculative choice.
    """
    tree = ast.parse(textwrap.dedent(inspect.getsource(handler)))
    function = next(node for node in tree.body if isinstance(node, ast.FunctionDef))
    candidates = set()
    for statement in function.body:
        for node in ast.walk(statement):
            if not isinstance(node, ast.Call) or not any(k.arg == "data" for k in node.keywords):
                continue
            target = handler.__globals__.get(node.func.id) if isinstance(node.func, ast.Name) else None
            if inspect.isclass(target) and issubclass(target, drf.BaseSerializer):
                candidates.add(target)
    if len(candidates) != 1:
        raise UnsupportedAdapter(f"{handler.__qualname__}: expected one input serializer, got {len(candidates)}")
    return candidates.pop()


def _value(field, world, path):
    if isinstance(field, drf.ChoiceField):
        choices = [value for value in field.choices if value not in ("", None)]
        if choices:
            return choices[0]
    if isinstance(field, drf.ManyRelatedField):
        return [_value(field.child_relation, world, path + "[]")]
    if isinstance(field, drf.RelatedField):
        queryset = field.get_queryset()
        model = getattr(queryset, "model", None)
        if world.space is None:
            raise UnsupportedAdapter(f"{path}: relation input requires a seeded tenant")
        for row in world.objects.values():
            if model and isinstance(row, model) and getattr(row, "makerspace_id", world.space.pk) == world.space.pk:
                if not queryset.filter(pk=row.pk).exists():
                    continue
                if isinstance(field, drf.SlugRelatedField):
                    return getattr(row, field.slug_field)
                if isinstance(field, drf.PrimaryKeyRelatedField):
                    return str(row.pk) if field.pk_field else row.pk
        raise UnsupportedAdapter(f"{path}: seed an authorized {model} relation")
    if isinstance(field, (drf.ListField, drf.ListSerializer)):
        count = max(getattr(field, "min_length", 0) or 0, 1)
        return [_value(field.child, world, path + "[]") for _ in range(count)]
    if isinstance(field, drf.BaseSerializer):
        return body_for(field, world)
    if isinstance(field, drf.BooleanField):
        return True
    if isinstance(field, drf.DecimalField):
        return str(max(Decimal("1"), field.min_value or Decimal("0")))
    if isinstance(field, (drf.IntegerField, drf.FloatField)):
        value = max(1, field.min_value or 0)
        return min(value, field.max_value) if field.max_value is not None else value
    if isinstance(field, drf.DateTimeField):
        return timezone.now().isoformat()
    if isinstance(field, drf.DateField):
        return timezone.localdate().isoformat()
    if isinstance(field, drf.UUIDField):
        return str(uuid4())
    if isinstance(field, drf.EmailField):
        return "census@example.test"
    if isinstance(field, drf.URLField):
        return "http://localhost:5000/member"
    if isinstance(field, drf.CharField):
        text = "census" * max(1, ((field.min_length or 1) + 5) // 6)
        return text[:field.max_length] if field.max_length else text
    raise UnsupportedAdapter(f"{path}: {type(field).__name__} requires a semantic input")


def body_for(serializer, world, overrides=None):
    values = dict(overrides or {})
    unknown = values.keys() - serializer.fields.keys()
    if unknown:
        raise UnsupportedAdapter(f"Unknown input fields: {sorted(unknown)}")
    for name, field in serializer.fields.items():
        if field.read_only:
            if name in values:
                raise UnsupportedAdapter(f"{name}: read-only input")
            continue
        if name not in values and field.required:
            values[name] = _value(field, world, name)
    return values


@dataclass
class PreparedRequest:
    client: object
    method: str
    path: str
    body: dict
    headers: dict

    def send(self):
        return self.client.generic(self.method, self.path, **self.headers) if self.method == "GET" else (
            getattr(self.client, self.method.lower())(self.path, self.body, format="json", **self.headers))


def prepare(path, method, world, *, transport="browser", overrides=None, headers=None):
    """Resolve the real mounted handler, derive and validate its request body."""
    try:
        client = world.clients[transport]
    except KeyError as exc:
        raise UnsupportedAdapter(f"Missing {transport} client") from exc
    match = resolve(path)
    callback = match.func
    view_cls = getattr(callback, "cls", None) or getattr(callback, "view_class", None)
    if view_cls is None:
        raise UnsupportedAdapter(f"{path}: function route needs a protocol adapter")
    view = view_cls(**getattr(callback, "initkwargs", {}))
    view.args, view.kwargs = (), match.kwargs
    view.action_map = getattr(callback, "actions", {})
    action = view.action_map.get(method.lower(), method.lower())
    view.action = action
    raw = APIRequestFactory().generic(method, path, **{
        **getattr(client, "_credentials", {}), **(headers or {})})
    raw.resolver_match = match
    view.request = view.initialize_request(raw)
    if world.actor is not None and view.request.user.pk != world.actor.pk:
        raise UnsupportedAdapter(f"{path}: client does not authenticate the seeded actor")
    serializer_cls = view.get_serializer_class() if hasattr(view, "get_serializer_class") else (
        request_serializer(getattr(view_cls, action)))
    view.format_kwarg = None
    context = view.get_serializer_context() if hasattr(view, "get_serializer_context") else {
        "request": view.request, "view": view}
    serializer = serializer_cls(context=context)
    body = body_for(serializer, world, overrides)
    checked = serializer_cls(data=body, context=context)
    if not checked.is_valid():
        raise UnsupportedAdapter(f"{path}: serializer rejected generated input: {checked.errors!r}")
    return PreparedRequest(client, method, path, body, headers or {})
