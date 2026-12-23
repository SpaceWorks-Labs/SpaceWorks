from urllib.parse import urlsplit

from django.conf import settings


# drf-spectacular's Swagger UI and Redoc start from an inline script and load their assets from this CDN.
_DOCS_CDN = "https://cdn.jsdelivr.net"
_DOCS_PATHS = frozenset({"/", "/docs/", "/redoc/", "/api/docs/"})
_DOCS_UPDATE = {"script-src": ["'unsafe-inline'", _DOCS_CDN], "style-src": [_DOCS_CDN], "img-src": [_DOCS_CDN],
                "font-src": [_DOCS_CDN]}


class AdminCspEvalMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path_info == "/control" or request.path_info.startswith("/control/"):
            # Unfold's standard Alpine build requires unsafe-eval, and its pages carry inline scripts; the
            # Django admin is superuser-gated, so keep both exceptions scoped to admin responses only.
            merged = dict(getattr(response, "_csp_update", None) or {})
            script_src = merged.get("script-src", [])
            if isinstance(script_src, str):
                script_src = [script_src]
            else:
                script_src = list(script_src)
            script_src += [value for value in ("'unsafe-eval'", "'unsafe-inline'") if value not in script_src]
            merged["script-src"] = script_src

            endpoint = getattr(settings, "AWS_S3_PUBLIC_ENDPOINT_URL", "") or ""
            if endpoint:
                parts = urlsplit(endpoint)
                if parts.scheme and parts.netloc:
                    origin = f"{parts.scheme}://{parts.netloc}"
                    img_src = merged.get("img-src", [])
                    if isinstance(img_src, str):
                        img_src = [img_src]
                    else:
                        img_src = list(img_src)
                    if origin not in img_src:
                        img_src.append(origin)
                    merged["img-src"] = img_src

            response._csp_update = merged
        elif request.path_info in _DOCS_PATHS:
            response._csp_update = {**_DOCS_UPDATE, **(getattr(response, "_csp_update", None) or {})}
        return response
