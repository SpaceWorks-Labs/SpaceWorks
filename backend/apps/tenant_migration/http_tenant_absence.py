"""Identify a missing tenant address without interpreting a view's input errors."""

from uuid import UUID

from django.apps import apps
from django.core.exceptions import ValidationError
from django.db import DatabaseError
from django.utils.translation import gettext

from apps.makerspaces.models import Makerspace

from .gate_errors import SourceMigrationGateUnavailable
from .http_tenant_registry import BODY_RESOLVERS
from .http_tenant_resolution import _integer


def _global_row_exists(label, field, value, owner):
    try:
        return apps.get_model(label)._base_manager.filter(**{field: value, f"{owner}__isnull": True}).exists()
    except (TypeError, ValueError, OverflowError, ValidationError):
        return False


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _body_address_present(request, kind, keys):
    data = getattr(request, "_source_gate_body", None)
    if not hasattr(data, "get"):
        return False
    if kind == "bulk":
        values = data.getlist("ids") if hasattr(data, "getlist") else data.get("ids")
        return isinstance(values, list) and 0 < len(values) <= 50 and all(_integer(value) for value in values)
    if kind == "body_token":
        return _text(data.get("token"))
    if kind == "body_slug":
        return _text(data.get(keys[0]))
    if kind == "body_object":
        return _integer(data.get(keys[0])) is not None
    if kind == "origin_body":
        return _integer(data.get("makerspace_id")) is not None or _text(data.get("payload"))
    return any(_text(data.get(key)) if key.endswith("_slug") else _integer(data.get(key)) for key in keys)


def tenant_target_absent(request, match, declaration, targets):
    """A missing address can share the refusal path. Optional selectors still reach the view."""
    kind, keys = declaration.resolver, declaration.selector
    try:
        if targets:
            # Body and path IDs can name a space without proving it exists.
            return not Makerspace.objects.filter(pk__in=targets).exists()
        if kind == "object":
            key, label, field, owner = keys
            # Some object endpoints accept account-wide PATs or platform API clients.
            return not _global_row_exists(label, field, match.kwargs[key], owner)
        if kind == "origin":
            if match.url_name == "admin-user-reset-password":
                # An existing account can validly have no tenant memberships.
                return not apps.get_model("accounts.User")._base_manager.filter(pk=match.kwargs["pk"]).exists()
            from apps.makerspaces.origin_scope_routes import MODEL_LOOKUPS

            if match.url_name in MODEL_LOOKUPS:
                label, owner = MODEL_LOOKUPS[match.url_name]
                pk = match.kwargs.get("pk", match.kwargs.get("product_pk"))
                if pk is not None and _global_row_exists(label, "pk", pk, owner):
                    return False
    except DatabaseError as exc:
        raise SourceMigrationGateUnavailable(gettext("The source migration write gate is unavailable.")) from exc
    if kind in {"slug", "holder", "programme", "programme_slug", "reimbursement", "path_token", "ledger_link"}:
        return True
    if kind in {"origin", "protected"}:
        return bool(match.captured_kwargs)
    if kind == "query":
        return any(_integer(request.GET.get(key)) for key in keys)
    if kind == "oauth_client":
        return _text(request.GET.get("client_id"))
    if kind == "device_header":
        try:
            device_id = request.headers.get("X-Device-Id", "")
            return str(UUID(device_id)) == device_id
        except ValueError:
            return False
    return kind in BODY_RESOLVERS and _body_address_present(request, kind, keys)
