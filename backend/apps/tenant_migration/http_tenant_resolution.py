"""Read-only tenant resolution before the source gate opens application dispatch."""

from hashlib import sha256
from uuid import UUID

from django.apps import apps
from django.core.exceptions import ValidationError
from django.core import signing
from django.db import DatabaseError
from django.http import Http404
from django.utils.translation import gettext
from rest_framework.exceptions import ParseError, UnsupportedMediaType

from .gate_errors import SourceMigrationGateUnavailable
from .http_tenant_public_links import ledger_link_target
from .http_tenant_registry import BODY_RESOLVERS, tenant_route


def declaration_for(match, method):
    route = match.route or ""
    declaration = tenant_route(route, match.view_name, method)
    if declaration is None and method in {"HEAD", "OPTIONS"}:
        declaration = tenant_route(route, match.view_name, "GET")
    return declaration


def _lookup(label, field, value, owner, **filters):
    if value is None or value == "":
        return None
    model = apps.get_model(label)
    try:
        return model._base_manager.filter(**{field: value}, **filters).values_list(owner, flat=True).first()
    except (TypeError, ValueError, OverflowError, ValidationError):
        return None


def _integer(value):
    if type(value) not in {str, int}:
        return None
    try:
        number = int(value)
    except ValueError:
        return None
    return number if 0 < number < 2**63 else None


def _slug(value):
    from apps.makerspaces.models import Makerspace
    from apps.makerspaces.servability import servable_queryset

    if not isinstance(value, str) or not (value := value.strip()):
        return None

    spaces = Makerspace.objects.filter(archived_at__isnull=True)
    # Match the public lookup's slug-before-code precedence. A suspended owner
    # only acts as a fallback so it cannot hide a servable slug or code.
    for scope in (servable_queryset(spaces), spaces.filter(lifecycle_state=Makerspace.LifecycleState.SUSPENDED)):
        target = (scope.filter(slug=value).values_list("pk", flat=True).first()
                  or scope.filter(public_code__iexact=value).values_list("pk", flat=True).first())
        if target is not None:
            return target
    return None


def _source_data(request, match):
    data = getattr(request, "data", None)
    if data is not None:
        return data
    if hasattr(request, "_source_gate_body"):
        return request._source_gate_body
    view_class = getattr(match.func, "cls", None)
    if view_class is None:
        return {}
    try:
        # Buffer the original bytes, including multipart boundaries, so DRF and
        # signature middleware can still consume the original request unchanged.
        request.body
        view = view_class(**match.func.initkwargs)
        if (actions := getattr(match.func, "actions", None)) is not None:
            view.action_map = actions
        view.setup(request, *match.args, **match.kwargs)
        parser_request = view.initialize_request(request, *match.args, **match.kwargs)
        request._source_gate_body = parser_request.data
    except (ParseError, UnsupportedMediaType):
        # The normal request owns its parser errors and authentication order.
        request._source_gate_body = {}
    return request._source_gate_body


def _body_targets(kind, selector, body, request):
    if kind == "origin_body":
        from apps.makerspaces.origin_scope_routes import authoritative_route_resolution

        # The origin resolver accepts a DRF Request. For pre-dispatch lookup
        # attach only the parsed data to the same request for the lookup's lifetime.
        if hasattr(request, "data"):
            return authoritative_route_resolution(request, raise_database_errors=True)[0]
        request.data = body
        try:
            return authoritative_route_resolution(request, raise_database_errors=True)[0]
        finally:
            del request.data
    if not hasattr(body, "get"):
        return set()
    if kind == "body":
        return _one(_selected_space(body, selector))
    if kind == "body_slug":
        value = body.get(selector[0])
        if not isinstance(value, str):
            return set()
        return _one(_lookup("makerspaces.Makerspace", "slug", value.strip(), "pk", archived_at__isnull=True))
    if kind == "body_object":
        key, label, field, owner = selector
        return _one(_lookup(label, field, _integer(body.get(key)), owner))
    if kind == "body_token":
        from apps.makerspaces.resource_grants_services import credential_digest

        label, namespace, owner = selector
        token = body.get("token")
        if not isinstance(token, str) or not token:
            return set()
        field = "claim_token_digest" if namespace == "events.speaker" else "token_digest"
        return _one(_lookup(label, field, credential_digest(token, namespace=namespace, purpose="invite"), owner))
    return set()


def _selected_space(values, keys):
    for key in keys:
        value = values.get(key)
        if value is not None and value != "":
            return _slug(value) if key.endswith("_slug") else _integer(value)
    return None


def _one(value):
    return {value} if value is not None else set()


def _special_target(kind, selector, request, match):
    kwargs = match.kwargs
    if kind == "ledger_link":
        return ledger_link_target(match.url_name, kwargs["token"])
    if kind == "download":
        from .http_tenant_downloads import download_target

        return download_target(match.url_name, kwargs)
    if kind == "holder":
        from apps.card_designs.holders import registered

        holder = registered().get(kwargs["kind"])
        if holder is not None:
            return _lookup(holder.model()._meta.label, "pk", kwargs["card_id"], "makerspace_id")
    if kind == "device_header":
        try:
            device_id = UUID(request.headers.get("X-Device-Id", ""))
        except ValueError:
            return None
        return _lookup("devices.Device", "pk", device_id, "makerspace_id")
    if kind == "path_token":
        if match.url_name == "public-technician-opt-in":
            from apps.maintenance.repairs.optin import makerspace_for_token

            # An unavailable bearer link follows missing-target admission for every caller.
            return makerspace_for_token(kwargs["token"])
        label, field, owner = selector
        return _lookup(label, field, sha256(kwargs["token"].encode()).hexdigest(), owner)
    if kind == "programme_slug":
        return _lookup("id_programmes.IdProgramme", "slug", kwargs["programme_slug"], "makerspace_id",
                       organization__slug=kwargs["slug"])
    if kind == "display":
        from apps.presence.views_display import header_token

        token = kwargs.get("token") or header_token(request)
        if token:
            return _lookup("presence.DisplayScreen", "token_digest", sha256(token.encode()).hexdigest(), "makerspace_id")
    if kind == "guest_pass":
        from apps.card_designs.wallet.guest import DOWNLOAD_SALT, DOWNLOAD_SECONDS

        try:
            value = signing.loads(kwargs["token"], salt=DOWNLOAD_SALT, max_age=DOWNLOAD_SECONDS)["pass"]
        except (signing.BadSignature, KeyError, TypeError, ValueError):
            return None
        return _lookup("makerspaces.GuestPass", "pk", value, "makerspace_id")
    if kind == "unsubscribe":
        from apps.notifications.views_preferences import decode_unsubscribe

        try:
            return _integer(decode_unsubscribe(kwargs["token"])["space"])
        except (signing.BadSignature, KeyError, TypeError, ValueError):
            return None
    if kind == "oauth_client":
        return _lookup("apiclients.OAuthAppRegistration", "application__client_id", request.GET.get("client_id"),
                       "makerspace_id")
    if kind == "bootstrap":
        from apps.makerspaces.platform import resolve_frontend

        tenant = resolve_frontend(tenant=request.GET.get("tenant"), slug=request.GET.get("slug"),
                                  origin=request.headers.get("Origin"), host=request.get_host())
        return getattr(tenant, "pk", None)
    return None


def resolve_tenant_targets(request, match, declaration):
    """A selector is ownership evidence only. All credentials and actions remain scoped."""
    if declaration is None or not declaration.tenant_scoped:
        return set()
    kind, selector = declaration.resolver, declaration.selector
    try:
        if kind == "id":
            return _one(_integer(match.kwargs[selector[0]]))
        if kind == "slug":
            return _one(_slug(match.kwargs[selector[0]]))
        if kind == "query":
            return _one(_selected_space(request.GET, selector))
        if kind == "object":
            key, label, field, owner = selector
            return _one(_lookup(label, field, match.kwargs[key], owner))
        if kind == "bulk":
            return set()  # The authenticated view resolves visible ownership.
        if kind in BODY_RESOLVERS:
            return _body_targets(kind, selector, _source_data(request, match), request)
        if kind == "origin":
            from apps.makerspaces.origin_scope_routes import authoritative_route_resolution

            targets, _ = authoritative_route_resolution(request, raise_database_errors=True)
            if not targets and "makerspace_slug" in match.kwargs:
                return _one(_slug(match.kwargs["makerspace_slug"]))
            return targets
        if kind in {"programme", "reimbursement"}:
            from apps.makerspaces.origin_scope_programme import programme_route_targets
            from apps.makerspaces.origin_scope_routes_reimbursements import reimbursement_route_targets

            resolve = programme_route_targets if kind == "programme" else reimbursement_route_targets
            return resolve(match.url_name, match.kwargs)[1]
        if kind == "protected":
            from apps.apiclients.scope_registry import SCOPE_REGISTRY, resolve_target

            entry = SCOPE_REGISTRY.get((match.view_name, request.method)) or SCOPE_REGISTRY.get((match.view_name, "GET"))
            target, found = resolve_target(request, entry)
            return _one(getattr(target, "pk", None)) if found else set()
        return _one(_special_target(kind, selector, request, match))
    except Http404:
        return set()
    except DatabaseError as exc:
        raise SourceMigrationGateUnavailable(gettext("The source migration write gate is unavailable.")) from exc


