"""Shared DRF inspection with owned inspectors, preserving method annotations.

DRF's DefaultSchema descriptor caches weak proxies. Accessing it on repeatedly
created fake views can recover a dead proxy (r1: 9,756 failures). Construct an
inspector explicitly and keep both it and its view alive for the whole inspection.
No global descriptor, permission, serializer or authenticator is patched.
"""
import inspect

from drf_spectacular.drainage import get_override
from rest_framework.schemas.inspectors import DefaultSchema
from rest_framework.settings import api_settings
from rest_framework.test import APIRequestFactory


def schema_view(operation, *, actor=None, kwargs=None):
    callback = operation.callback
    cls = getattr(callback, "cls", None)
    if cls is None:
        raise ValueError("A Django form/protocol needs its own adapter: " + operation.key)
    view = cls(**getattr(callback, "initkwargs", {}))
    view.args, view.kwargs = (), dict(kwargs or {})
    view.format_kwarg = None
    view.swagger_fake_view = True
    actions = getattr(callback, "actions", None)
    if actions is not None:
        view.action_map = actions
    raw = APIRequestFactory().generic(operation.method, operation.path)
    view.request = view.initialize_request(raw)
    if actor is not None:
        # Context for validation only. HTTP clients use real signed JWTs below.
        view.request.user = actor
    # Only a ViewSet action map selects a handler by action. APIViews may use
    # `action` as domain data (CredentialRotateView.action == "rotate").
    action = actions[operation.method.lower()] if actions is not None else operation.method.lower()
    handler = getattr(view, action)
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
