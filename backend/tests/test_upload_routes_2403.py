"""Decision 2403: only listed upload routes take more than 1 MiB, and they ask who is sending first."""
import json
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest
from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.http import HttpResponse
from django.test import RequestFactory
from django.urls import Resolver404, URLResolver, get_resolver, resolve, reverse
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import force_authenticate

from apps.admin_api.permissions import IsActiveStaff
from apps.core import request_limit
from apps.core.request_limit import (BODY_MAX_BYTES, REQUEST_MAX_BYTES, UPLOAD_ROUTES,
                                     ControlPlaneUploadMiddleware, RequestSizeLimitMiddleware)

ROOT = Path(__file__).resolve().parents[2]
UUID_ARG = UUID("00000000-0000-0000-0000-000000000001")


class Unread:
    """A request body that fails the test as soon as anything reads it."""

    def read(self, *args, **kwargs):
        raise AssertionError("the body was read")

    readline = read


def _request(path, method="POST", length=3 * BODY_MAX_BYTES, **extra):
    if length is not None:
        extra["CONTENT_LENGTH"] = str(length)
    return RequestFactory().generic(method, path, content_type="multipart/form-data; boundary=x",
                                    **{"wsgi.input": Unread()}, **extra)


def _run(request):
    reached = []
    response = RequestSizeLimitMiddleware(lambda r: reached.append(r) or HttpResponse())(request)
    return response, bool(reached)


ROUTES = [
    # url name, method, path, the right check the view makes before the body (None: its permission class)
    ("admin-card-photo-batch-files", "POST", "admin/makerspaces/1/card-photo-batches/1/files",
     "apps.card_designs.photo_batch.get_batch"),
    ("tenant-migration-imports", "POST", "admin/platform/tenant-migrations/imports", None),
    ("tenant-migration-import-archive-chunk", "PATCH",
     f"admin/platform/tenant-migrations/imports/{UUID_ARG}/archive", None),
    ("inventory-import-preview", "POST", "admin/makerspace/1/inventory/import/preview",
     "apps.admin_api.views_bulk._authorized_makerspace"),
    ("inventory-import-apply", "POST", "admin/makerspace/1/inventory/import/apply",
     "apps.admin_api.views_bulk._authorized_makerspace"),
    ("inventory-import-sheet", "POST", "admin/makerspace/1/inventory/import/sheet",
     "apps.admin_api.views_bulk_sheet._authorized_makerspace"),
    ("inventory-import-jobs", "POST", "admin/makerspace/1/inventory/import/jobs",
     "apps.admin_api.views_bulk._authorized_makerspace"),
    ("admin-member-import-preview", "POST", "admin/makerspaces/1/members/import/preview",
     "apps.admin_api.views_membership_erasure_import.staff_space"),
    ("admin-member-import-apply", "POST", "admin/makerspaces/1/members/import/apply",
     "apps.admin_api.views_membership_erasure_import.staff_space"),
    ("admin-booking-website-assets", "POST", "admin/spaces/1/website/assets/",
     "apps.bookings.views_website_admin.target_for"),
    ("admin-event-website-assets", "POST", "admin/events/1/website/assets/",
     "apps.events.views_website_admin.target_for"),
    ("admin-series-website-assets", "POST", "admin/event-series/1/website/assets/",
     "apps.events.views_website_admin.target_for"),
    ("makerspace-public-page-assets", "POST", "admin/makerspaces/1/public-page/assets/",
     "apps.makerspaces.public_page_editor_views.services.read_state"),
    ("organization-public-page-assets", "POST", "admin/organizations/1/public-page/assets/",
     "apps.makerspaces.public_page_editor_views.services.read_state"),
    ("admin-space-notice-image", "POST", "admin/makerspaces/1/space-notices/1/image",
     "apps.notifications.views_notices._staff_space"),
    ("admin-space-pack", "POST", "admin/makerspace/1/space-pack",
     "apps.admin_api.views_space_packs.authorized_space"),
    ("admin-id-programme-import", "POST", "admin/id-programmes/1/imports",
     "apps.id_programmes.views_cards.programme_for"),
    ("admin-id-programme-import-preview", "POST", "admin/id-programmes/1/imports/preview",
     "apps.id_programmes.views_cards.programme_for"),
]


def test_the_table_below_covers_the_whole_list():
    assert {name for name, *_ in ROUTES} == UPLOAD_ROUTES
    for name, _, path, _ in ROUTES:
        assert resolve(f"/api/v1/{path}").url_name == name


def test_an_ordinary_route_stops_at_1_mib_and_needs_a_length():
    path = "/api/v1/auth/login"
    for request in (_request(path, length=BODY_MAX_BYTES + 1),
                    _request(path, length=None, HTTP_TRANSFER_ENCODING="chunked")):
        response, reached = _run(request)
        assert response.status_code == 413 and b"request_too_large" in response.content and not reached
    assert _run(_request(path, length=BODY_MAX_BYTES))[1]
    assert not _run(_request("/api/v1/no-such-route", length=BODY_MAX_BYTES + 1))[1]


@pytest.mark.parametrize("name,method,path,check", ROUTES, ids=[r[0] for r in ROUTES])
def test_a_listed_route_takes_more_and_reads_nothing_before_sign_in_and_right(name, method, path, check,
                                                                              monkeypatch):
    path = f"/api/v1/{path}"
    assert _run(_request(path, method))[1]
    assert not _run(_request(path, method, length=REQUEST_MAX_BYTES + 1))[1]

    match = resolve(path)
    assert getattr(match.func, "csrf_exempt", False), "CSRF would read the form first"
    anonymous = _request(path, method)
    anonymous.user = AnonymousUser()
    assert match.func(anonymous, *match.args, **match.kwargs).status_code in (401, 403)

    def refuse(*args, **kwargs):
        raise PermissionDenied()

    if check:
        monkeypatch.setattr(check, refuse)
        monkeypatch.setattr(IsActiveStaff, "has_permission", lambda *a: True)
    signed_in = _request(path, method)
    force_authenticate(signed_in, user=SimpleNamespace(
        pk=1, id=1, is_authenticated=True, is_active=True, is_superuser=False, role="requester", access_status="active"))
    assert match.func(signed_in, *match.args, **match.kwargs).status_code == 403


def test_the_admin_takes_a_large_form_only_from_a_signed_in_session():
    order = settings.MIDDLEWARE
    control = order.index("apps.core.request_limit.ControlPlaneUploadMiddleware")
    assert order.index("django.contrib.auth.middleware.AuthenticationMiddleware") < control
    assert order.index("config.admin_access.AdminSuperuserOnlyMiddleware") < control
    path = reverse("admin:index") + "inventory/inventoryproduct/"
    for signed_in, expected in ((False, 413), (True, 200)):
        request = _request(path)
        assert _run(request)[1]
        request.user = SimpleNamespace(is_authenticated=signed_in)
        assert ControlPlaneUploadMiddleware(lambda r: HttpResponse())(request).status_code == expected


# ---- guard: a new file or big-text input is listed, or shown to stay under 1 MiB ----

BIG_TEXT_CHARS = 100_000


def _proven_small():
    """Unlisted routes that take a file or big text, with the most their request can weigh."""
    from apps.card_designs.csv_merge import MAX_BYTES as CSV_BYTES
    from apps.events.mentoring.import_parser import MAX_BYTES as TEAMS_BYTES

    templates = 200_000 * 4 + 20_000          # one HTML body, up to 4 bytes a character
    wallet = 5 * 100_000 + 20_000             # five PEM or JSON credentials, ASCII
    return {
        "admin-team-teams-import-preview": TEAMS_BYTES + 4096,  # the file and its form fields
        "admin-card-design-csv-merge": CSV_BYTES * 3,           # escaped JSON of the byte-capped CSV
        "admin-email-template-preview": templates,
        "admin-email-template-detail": templates,
        "admin-machine-type-email-template-detail": templates,
        "admin-wallet-credentials": wallet,
        "admin-platform-wallet-credentials": wallet,
        "device-adapter-media-snapshot": 700_000 + 1024,
    }


def _inputs():
    """url name of every documented operation that takes a file or a big text."""
    document = json.loads((ROOT / "frontend/openapi-schema.json").read_text(encoding="utf-8"))
    schemas = document["components"]["schemas"]

    def heavy(schema, seen=()):
        ref = schema.get("$ref")
        if ref:
            return ref not in seen and heavy(schemas[ref.split("/")[-1]], (*seen, ref))
        if schema.get("format") == "binary" or schema.get("maxLength", 0) >= BIG_TEXT_CHARS:
            return True
        parts = [*(schema.get("properties") or {}).values(), schema.get("items") or {},
                 *(x for key in ("allOf", "oneOf", "anyOf") for x in schema.get(key, []))]
        return any(heavy(part, seen) for part in parts if part)

    found = {}
    for path, operations in document["paths"].items():
        for method, operation in operations.items():
            content = operation.get("requestBody", {}).get("content", {}) if isinstance(operation, dict) else {}
            if any(kind == "application/offset+octet-stream" or heavy(body.get("schema") or {})
                   for kind, body in content.items()):
                found[f"{method.upper()} {path}"] = _name_of(path)
    return found


def _name_of(path):
    import re

    for value in ("1", str(UUID_ARG)):
        try:
            return resolve(re.sub(r"\{[^}]+\}", value, path)).url_name
        except Resolver404:
            continue
    raise AssertionError(f"no route for {path}")


def test_every_documented_file_or_big_text_input_is_listed_or_small():
    small = _proven_small()
    assert all(size < BODY_MAX_BYTES for size in small.values())
    unaccounted = {where: name for where, name in _inputs().items()
                   if name not in UPLOAD_ROUTES and name not in small}
    assert not unaccounted, unaccounted


def _views(patterns):
    for pattern in patterns:
        if isinstance(pattern, URLResolver):
            yield from _views(pattern.url_patterns)
        else:
            yield pattern


def test_every_view_that_asks_for_a_file_parser_is_listed_or_small():
    from rest_framework.parsers import FileUploadParser, MultiPartParser

    unaccounted = set()
    for pattern in _views(get_resolver().url_patterns):
        view = getattr(pattern.callback, "cls", None)
        own = getattr(view, "__dict__", {}).get("parser_classes", ())
        if any(issubclass(p, (MultiPartParser, FileUploadParser)) for p in own):
            if pattern.name not in UPLOAD_ROUTES and pattern.name not in _proven_small():
                unaccounted.add(f"{pattern.name}: {view.__name__}")
    assert not unaccounted, unaccounted


def test_direct_uploads_to_storage_do_not_pass_these_limits():
    assert "client_max_body_size 20481m" in (ROOT / "scripts/setup-proxy-config.sh").read_text(encoding="utf-8")
    assert request_limit.REQUEST_MAX_BYTES < 20481 * 1024 * 1024


@pytest.mark.django_db  # several layers look things up for every request
@pytest.mark.parametrize("name,method,path", [r[:3] for r in ROUTES], ids=[r[0] for r in ROUTES])
def test_no_layer_reads_an_anonymous_upload(name, method, path):
    from django.core.handlers.wsgi import WSGIHandler

    response = WSGIHandler().get_response(_request(f"/api/v1/{path}", method, HTTP_HOST="localhost"))
    assert response.status_code in (401, 403, 404), response.status_code
