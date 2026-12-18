"""Keep deferred rendering and streaming inside events strict scope too.

The strict HTTP entry is also where a decision-583 fence violation becomes its
typed response: status 500, ``code`` ``events_admission_required``, a fixed
translated ``detail`` (R26 finding 6). The fence stays fail-closed: the
violation is raised before any private work, and nothing after it runs.
"""
from functools import wraps
from inspect import iscoroutinefunction

from django.http import JsonResponse

from apps.encryption.events_admission import EventsAdmissionRequired, is_strict_entry, mark_strict_entry, strict_entry, strict_scope


def admission_refusal(exc):
    return JsonResponse({"detail": str(exc.default_detail), "code": exc.code}, status=exc.status_code)


def _typed_render(render):
    @wraps(render)
    def guarded(*args, **kwargs):
        try:
            return render(*args, **kwargs)
        except EventsAdmissionRequired as exc:
            typed = admission_refusal(exc)
            response = getattr(render, "__self__", None)
            if response is None:
                raise
            response.status_code, response.content = typed.status_code, typed.content
            response["Content-Type"] = typed["Content-Type"]
            return response
    return guarded


def http_entry(callback):
    if is_strict_entry(callback) and getattr(callback, "_events_http_entry", False):
        return callback

    def protect(response):
        if callable(getattr(response, "render", None)) and not getattr(response, "is_rendered", True):
            response.render = _typed_render(strict_entry(response.render))
        if getattr(response, "streaming", False):
            response._resource_closers = [strict_entry(close) for close in response._resource_closers]
            content = response.streaming_content
            if response.is_async:
                async def stream():
                    iterator = aiter(content)
                    while True:
                        with strict_scope(fresh=True):
                            try:
                                chunk = await anext(iterator)
                            except StopAsyncIteration:
                                return
                        yield chunk
            else:
                def stream():
                    iterator = iter(content)
                    while True:
                        with strict_scope(fresh=True):
                            try:
                                chunk = next(iterator)
                            except StopIteration:
                                return
                        yield chunk
            response.streaming_content = stream()
        return response

    if iscoroutinefunction(callback):
        @wraps(callback)
        async def response_entry(*args, **kwargs):
            return protect(await callback(*args, **kwargs))
        scoped = strict_entry(response_entry, request=True)

        @wraps(callback)
        async def wrapped(*args, **kwargs):
            try:
                return await scoped(*args, **kwargs)
            except EventsAdmissionRequired as exc:
                return admission_refusal(exc)
    else:
        @wraps(callback)
        def response_entry(*args, **kwargs):
            return protect(callback(*args, **kwargs))
        scoped = strict_entry(response_entry, request=True)

        @wraps(callback)
        def wrapped(*args, **kwargs):
            try:
                return scoped(*args, **kwargs)
            except EventsAdmissionRequired as exc:
                return admission_refusal(exc)

    # Keep the documented chain: entry -> strict scope -> response_entry -> view.
    wrapped.__wrapped__ = scoped
    mark_strict_entry(wrapped)
    wrapped._events_http_entry = True
    return wrapped


def http_dispatch(callback):
    """Scope dispatch without exporting its wrapper chain onto future URL views.

    Django's as_view copies dispatch.__dict__ onto its standard URL callback.
    Keeping __wrapped__ there would splice our scope into that callback's chain
    and make a later mount uninspectable again. Keep the scope reference under
    its own name; the executable scope and strict-entry identity are unchanged.
    """
    if is_strict_entry(callback) and getattr(callback, "_events_dispatch_entry", False):
        return callback
    entry = http_entry(callback)
    entry._events_scope_entry = entry.__wrapped__
    del entry.__wrapped__
    entry._events_dispatch_entry = True
    return entry
