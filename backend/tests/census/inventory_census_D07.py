"""D07 discovery and transport helpers; no product authorization is replaced."""
import re
import inspect
from datetime import timedelta
from unittest.mock import patch
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from uuid import UUID

from django.urls import URLPattern, URLResolver, get_resolver, resolve
from tests.census.source_census_D07 import source_inventory  # re-export for the census

BACKEND = Path(__file__).resolve().parents[2]
METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS", "TRACE"})
PARAM = re.compile(r"<(?:(\w+):)?(\w+)>")
MISSING = 987654321

# These are dimensions of a probe, not exclusions of object routes. In particular,
# public and member object operations remain in discovery and the coverage guard.
EXEMPTIONS = {
    "HEAD": "DRF aliases GET; its empty response body cannot carry the JSON error code.",
    "OPTIONS": "DRF metadata negotiation is not an object read or a staff command.",
}
SHADOWED_MOUNTS = {
    ("admin:operations_stocktransfer_add", "/control/operations/stocktransfer/add/"):
        "StockTransferAdmin.get_urls prepends its service-backed add_transfer_view before ModelAdmin.add_view; Django resolves the first match.",
}


@dataclass(frozen=True)
class Operation:
    path: str
    name: str
    method: str
    callback: object

    @property
    def key(self):
        return self.name, self.method, self.path

    @property
    def cls(self):
        return getattr(self.callback, "cls", None) or getattr(self.callback, "view_class", None)

    @property
    def bare_name(self):
        return self.name.rsplit(":", 1)[-1]


def walk(patterns, prefix="", namespaces=(), *, api_only=True):
    for pattern in patterns:
        path = prefix + str(pattern.pattern)
        if isinstance(pattern, URLResolver):
            child = namespaces + ((pattern.namespace,) if pattern.namespace else ())
            yield from walk(pattern.url_patterns, path, child, api_only=api_only)
        elif isinstance(pattern, URLPattern) and (not api_only or path.lstrip("^").startswith("api/")):
            name = pattern.name or f"<unnamed@{path}>"
            yield "/" + path, ":".join((*namespaces, name)), pattern.callback


@lru_cache(maxsize=2)
def operations(api_only=True):
    found = []
    for path, name, callback in walk(get_resolver().url_patterns, api_only=api_only):
        cls = getattr(callback, "cls", None) or getattr(callback, "view_class", None)
        actions = getattr(callback, "actions", None)
        if actions is not None:
            methods = {method.upper() for method in actions}
        elif cls is not None:
            methods = {method.upper() for method in cls.http_method_names
                       if callable(getattr(cls, method, None))}
            if getattr(callback, "cls", None) is None:
                methods |= {"POST", "PUT", "PATCH", "DELETE"}  # Decision 581: include Django 405s.
        else:
            # Unknown function callbacks must get a reviewed protocol adapter.
            methods = set(METHODS)  # An unrestricted function accepts every verb; protocol gaps stay visible.
        found.extend(Operation(path, name, method, callback) for method in sorted(methods)
                     if method not in EXEMPTIONS)
    unique = {}
    for op in found:
        previous = unique.get(op.key)
        if previous is not None:
            signature = lambda item: (item.cls, getattr(item.callback, "actions", None),
                                      getattr(item.callback, "initkwargs", None),
                                      getattr(item.callback, "view_initkwargs", None),
                                      inspect.unwrap(item.callback).__module__,
                                      inspect.unwrap(item.callback).__qualname__)
            if signature(previous) != signature(op):
                assert (op.name, op.path) in SHADOWED_MOUNTS, ("Conflicting D07 mount", op.key)
                assert inspect.unwrap(previous.callback).__qualname__ == "StockTransferAdmin.add_transfer_view"
                assert inspect.unwrap(op.callback).__qualname__ == "ModelAdmin.add_view"
            continue  # Resolver order is authoritative, including exact duplicates.
        unique[op.key] = op
    return tuple(sorted(unique.values(), key=lambda op: op.key))


def staff(op):
    from apps.accounts.delegated_routes import DELEGABLE, MEMBERSHIP_ONLY, PLATFORM_ONLY, route_class

    return route_class(op.bare_name) in {DELEGABLE, MEMBERSHIP_ONLY, PLATFORM_ONLY}


def role_subject(op):
    """A staff-class route whose outcome the tenant ROLE matrix decides (round 13, decision 1064).

    `staff()` mirrors the product's surface registry. A token / station / own-account / platform-gate route sits in that
    registry but no tenant action gates it (`adapters.d07_non_role`), and an organization route is decided by
    OrganizationMembership authority (`adapters.d07_org_kind`); the role matrix and its coverage guard skip both, and each
    has its own HTTP proof, so no staff operation is left uncounted."""
    from tests.census.adapters.d07_non_role import is_non_role
    from tests.census.adapters.d07_org_kind import is_org_derived
    from tests.census.adapters.d07_org_page_kind import is_org_page  # round 14e: the organization page-editor mounts
    return staff(op) and not is_non_role(op) and not is_org_derived(op) and not is_org_page(op)


def kwargs_for(op, *, tenant=MISSING, object_id=MISSING):
    result = {}
    for converter, name in PARAM.findall(op.path):
        if name in {"makerspace_id", "makerspace_pk"}:
            value = tenant
        elif converter == "int":
            value = object_id
        elif converter == "uuid":
            value = UUID(int=object_id)
        else:
            value = "d07-missing"
        result[name] = value
    return result


def url_for(op, kwargs):
    # Preserve the resolver's exact alias instead of reverse(name), which can pick
    # another mounted path with the same qualified name.
    path = PARAM.sub(lambda match: str(kwargs[match[2]]), op.path)
    assert not any(part in path for part in ("(?", "^", "$")), (op.key, "Add regex support")
    match = resolve(path)
    assert match.view_name == op.name, (op.key, match.view_name)
    return path


def send(client, op, *, tenant=MISSING, object_id=MISSING, body=None, query=None, bindings=None):
    from django.core.cache import cache
    from urllib.parse import urlencode

    cache.clear()
    url = url_for(op, {**kwargs_for(op, tenant=tenant, object_id=object_id), **(bindings or {})})
    if query:
        url += "?" + urlencode(query)
    if op.method == "GET":
        return client.get(url)
    from apps.tenant_migration.import_chunk_parser import OffsetChunkParser
    if OffsetChunkParser in getattr(op.cls, "parser_classes", ()):
        # The authenticator may parse before the permission refusal. Exercise
        # the actual binary protocol rather than failing with a JSON 415 first.
        chunk = body if isinstance(body, bytes) else b"x"
        return getattr(client, op.method.lower())(url, chunk, content_type=OffsetChunkParser.media_type,
                                                 HTTP_UPLOAD_OFFSET="0")
    from rest_framework.parsers import JSONParser, MultiPartParser
    parsers = getattr(op.cls, "parser_classes", ())
    def has_file(value):
        if isinstance(value, dict):
            return any([has_file(item) for item in value.values()])
        if isinstance(value, (list, tuple)):
            return any([has_file(item) for item in value])
        if hasattr(value, "read"):
            value.seek(0)  # Reuse the exact upload for foreign AND missing probes.
            return True
        return False
    uploads = has_file(body)
    encoding = "multipart" if MultiPartParser in parsers and (JSONParser not in parsers or uploads) else "json"
    # Command protocols bind the header to the same UUID as the validated body.
    # Supplying it lets child-scope probes reach authorization instead of input
    # rejection (r3: 40 parameters). Authentication/permissions stay untouched.
    command_id = body.get("operation_id") if isinstance(body, dict) else None
    headers = {"HTTP_IDEMPOTENCY_KEY": str(command_id)} if command_id is not None else {}
    return getattr(client, op.method.lower())(url, body or {}, format=encoding, **headers)


def answer(response):
    data = getattr(response, "data", None)
    content_type = getattr(response, "headers", {}).get("Content-Type", "").split(";", 1)[0]
    if data is None and content_type.endswith("json"):
        import json
        data = json.loads(response.content)
    # Only an error-shaped body carries the error code: a 2xx domain body may have its own `code` field (a Box, a QR).
    return response.status_code, data.get("code") if isinstance(data, dict) and response.status_code >= 400 else None


def clients_for(actor, home):
    """Both clients exercise the live JWT authenticator, including route policy."""
    from apps.accounts.services_device_tokens import issue_device_token_pair
    from apps.accounts.staff_identity import has_staff_role
    from rest_framework.test import APIClient
    from tests.accounts.account_factories import device_grant
    from tests.stage4.helpers import bearer_client

    from apps.accounts.tokens import SpaceWorksAccessToken
    # The module census outlives the normal access-token TTL (r1: 3,376
    # expiry failures). Only the test issuer's lifetime changes; every JWT,
    # grant, account-state, MFA and tenant validation remains active.
    with patch.object(SpaceWorksAccessToken, "lifetime", timedelta(days=1)):
        browser = bearer_client(actor, recent=True)
        grant = device_grant(actor, **({"staff_makerspace_id": home.pk} if has_staff_role(actor, home.pk) else {}))
        access, _refresh, family = issue_device_token_pair(actor, grant)
    # Match the browser's recent=True control with the native session's actual
    # server-owned binding (reauthentication.binding), never a JWT timestamp.
    from django.utils import timezone
    from apps.accounts.models_reauthentication import ReauthenticationSession
    from apps.accounts.reauthentication import versions
    ReauthenticationSession.objects.update_or_create(session_id="device:" + str(family.pk), defaults={
        "user": actor, "surface": "member", "auth_time": timezone.now(), **versions(actor)})
    native = APIClient()
    native.credentials(HTTP_AUTHORIZATION=f"Bearer {access}", HTTP_X_MAKERSPACE_ID=str(home.pk))
    return {"browser": browser, "native": native}
