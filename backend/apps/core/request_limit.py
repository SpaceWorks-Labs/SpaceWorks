"""How large one request to the application may be (decisions 2402 and 2403).

Ordinary requests stop at 1 MiB, which the shipped Caddy holds completely before the app sees it, so a
slow sender never occupies a worker with them. Only the routes in ``UPLOAD_ROUTES`` take more, up to
10 MiB; each checks sign-in and right from the headers before it reads the body. Both refusals happen
before anything reads the body. Larger files go in several requests, or straight to object storage.
"""
from django.http import JsonResponse
from django.urls import Resolver404, resolve, reverse
from django.utils.translation import gettext

BODY_MAX_BYTES = 1024 * 1024
REQUEST_MAX_BYTES = 10 * 1024 * 1024

# URL names. A new entry needs a sign-in and right check that runs before the body is read
# (tests/test_upload_routes_2403.py).
UPLOAD_ROUTES = frozenset({
    "admin-card-photo-batch-files",
    "tenant-migration-imports",
    "tenant-migration-import-archive-chunk",
    "inventory-import-preview",
    "inventory-import-apply",
    "inventory-import-sheet",
    "inventory-import-jobs",
    "admin-member-import-preview",
    "admin-member-import-apply",
    "admin-booking-website-assets",
    "admin-event-website-assets",
    "admin-series-website-assets",
    "makerspace-public-page-assets",
    "organization-public-page-assets",
    "admin-space-notice-image",
    "admin-space-pack",
    "admin-id-programme-import",
    "admin-id-programme-import-preview",
})


def _refusal():
    return JsonResponse({"code": "request_too_large",
                         "detail": gettext("That is too large to send in one request.")}, status=413)


def _route(request):
    try:
        return resolve(request.path_info, urlconf=getattr(request, "urlconf", None)).url_name
    except Resolver404:
        return None


class RequestSizeLimitMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        try:
            length = int(request.META.get("CONTENT_LENGTH") or 0)
        except ValueError:
            length = 0
        unsized = (not request.META.get("CONTENT_LENGTH")
                   and "chunked" in request.META.get("HTTP_TRANSFER_ENCODING", "").lower())
        if length > REQUEST_MAX_BYTES:
            return _refusal()
        if length > BODY_MAX_BYTES or unsized:
            if request.path_info.startswith(reverse("admin:index")):
                # Django admin's import and picture forms; ControlPlaneUploadMiddleware asks who is sending.
                request.control_plane_upload = True
            elif _route(request) not in UPLOAD_ROUTES:
                return _refusal()
        return self.get_response(request)


class ControlPlaneUploadMiddleware:
    """A large body for the Django admin needs a signed-in console session.

    After the session and admin access checks, before CSRF reads the form.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if getattr(request, "control_plane_upload", False) and not request.user.is_authenticated:
            return _refusal()
        return self.get_response(request)
