"""One number for the largest request the application takes (decision 2402).

Every shipped proxy refuses more, and so does this middleware, for a deployment behind a proxy that
allows more. Larger files go in several requests, or straight to object storage.
"""
from django.http import JsonResponse
from django.utils.translation import gettext

REQUEST_MAX_BYTES = 10 * 1024 * 1024


class RequestSizeLimitMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        try:
            length = int(request.META.get("CONTENT_LENGTH") or 0)
        except ValueError:
            length = 0
        if length > REQUEST_MAX_BYTES:
            # Refused before the body is read.
            return JsonResponse({"code": "request_too_large",
                                 "detail": gettext("That is too large to send in one request.")}, status=413)
        return self.get_response(request)
