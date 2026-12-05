"""Decision 583: events-only runtime custody; ordinary callers keep their policy.

Grant checks perform no broker work. Raw-envelope checks resolve event metadata.
Grants belong to the current thread AND asyncio task, since ContextVar values
are copied into child tasks.
"""
import asyncio
import logging
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import wraps
from inspect import iscoroutinefunction, isgeneratorfunction, signature, unwrap
from threading import get_ident
from weakref import WeakSet

from django.utils.translation import gettext_lazy as _


logger = logging.getLogger(__name__)
_strict = ContextVar("events_strict_admission", default=False)
_grant = ContextVar("events_private_admission", default=None)
_address = ContextVar("events_addressed_event", default=None)
_scope = ContextVar("events_admission_lifetime", default=None)
_holder = ContextVar("events_request_admission", default=None)
_STRICT = WeakSet()  # Identity, not an attribute: functools.wraps copies __dict__.
_CLEARED = object()  # Explicitly cleared: never falls back to the request admission.


class EventsAdmissionRequired(RuntimeError):
    """A programming error, never a user error: private events work ran without live admission.

    Deliberately NOT an APIException: domain code that converts APIException
    refusals into skips or 404s must never mask a fence violation. Every events
    route and native callback maps it at its strict HTTP entry
    (``apps.events.runtime_responses.http_entry``) to the canonical typed body
    ``{"detail": ..., "code": "events_admission_required"}`` with status 500. The
    detail is fixed and names no tenant, event, subject or field.
    """
    code = "events_admission_required"
    status_code = 500
    default_detail = _("Events private access requires matching live admission.")

    def __init__(self):
        super().__init__("Events private access requires matching live admission.")
        logger.error("events_admission_required", extra={
            "event": "events_admission_required", "strict": _strict.get(),
            "granted": isinstance(_grant.get(), AdmissionGrant), "addressed_event_id": _address.get()})


def _execution():
    try:
        task = asyncio.current_task()
    except RuntimeError:
        task = None
    return get_ident(), task


@dataclass(frozen=True)
class AdmissionGrant:
    events: frozenset
    tenants: frozenset
    accounts: frozenset
    subject: tuple
    capabilities: tuple
    execution: tuple
    scope: object
    lease: object
    # None: event-wide authority (staff/system). Otherwise the only member accounts
    # whose own rows this admission may open - a typed owner subject (R26 finding 2).
    members: object = None


@dataclass
class _Lifetime:
    active: bool = True


@dataclass
class _Holder:
    """Request-level read admission shared by one fresh entry and its non-fresh callees."""
    lifetime: object
    grant: object = None
    execution: tuple = None


def strict_active():
    return _strict.get()


@contextmanager
def strict_scope(event_id=None, *, fresh=False, request=False):
    lifetime = _Lifetime()
    scope_token = _scope.set(lifetime)
    strict_token = _strict.set(True)
    grant_token = _grant.set(None if fresh else _grant.get())
    # Only an HTTP/native REQUEST entry holds a request read admission; any other
    # fresh entry (command, task) starts without one and must admit itself.
    holder_token = _holder.set((_Holder(lifetime, execution=_execution()) if request else None) if fresh else _holder.get())
    address_token = _address.set(event_id if fresh or event_id is not None else _address.get())
    try:
        yield
    finally:
        lifetime.active = False
        _scope.reset(scope_token)
        _holder.reset(holder_token)
        _grant.reset(grant_token)
        _address.reset(address_token)
        _strict.reset(strict_token)


def issue_grant(*, event_ids, tenant_ids, account_ids, subject, capabilities, members=None):
    if strict_active():
        clear_grant()
        _grant.set(AdmissionGrant(frozenset(event_ids), frozenset(tenant_ids),
            frozenset(account_ids), tuple(subject), tuple(capabilities), _execution(), _scope.get(), _Lifetime(),
            None if members is None else frozenset(members)))


def effective_grant():
    """The scope's own grant; with none ever set, the entry's request read admission."""
    grant = _grant.get()
    if grant is _CLEARED:
        return None
    if grant is None:
        holder = _holder.get()
        return holder.grant if holder is not None else None
    return grant


def current_grant():
    require_grant()
    return effective_grant()


def clear_grant():
    grant = _grant.get()
    if isinstance(grant, AdmissionGrant) and grant.scope is _scope.get():
        grant.lease.active = False
    _grant.set(_CLEARED)


def own_grant_active():
    return isinstance(_grant.get(), AdmissionGrant)


def publish_request_grant(grant):
    """R26-3: a standing-preserving read admission outlives the callee that ran it.

    It is merged into the holder of the enclosing HTTP/native request entry,
    never into a fresh command or task nested inside it.
    """
    holder = _holder.get()
    if not has_request_holder() or grant is None:
        return
    require_grant()
    prior = holder.grant if holder.grant is not None and holder.grant.lease.active else None
    merge = (lambda name: getattr(grant, name) | getattr(prior, name)) if prior else (lambda name: getattr(grant, name))
    holder.grant = AdmissionGrant(merge("events"), merge("tenants"), merge("accounts"), ("request read admission",),
        grant.capabilities, _execution(), holder.lifetime, _Lifetime())
    if prior is not None:
        prior.lease.active = False


def has_request_holder():
    holder = _holder.get()
    return holder is not None and holder.lifetime.active and holder.execution == _execution()


def request_grant_covers(event_id):
    holder = _holder.get()
    return (has_request_holder() and holder.grant is not None and holder.grant.lease.active
            and event_id in holder.grant.events)


def require_grant(*, tenant_id=None, event_id=None, account_id=None):
    if not strict_active():
        return
    grant = effective_grant()
    if (grant is None or not grant.scope.active or not grant.lease.active
            or grant.execution != _execution() or not grant.capabilities
            or _address.get() is not None and _address.get() not in grant.events
            or tenant_id is not None and tenant_id not in grant.tenants
            or event_id is not None and event_id not in grant.events
            or account_id is not None and account_id not in grant.accounts):
        raise EventsAdmissionRequired()


def require_admitted(**scope):
    """Events-OWNED private engines (credentials, DOB preparation, name preparation).

    They have no non-events caller, so absence of strict scope is itself a missing
    admission: a cross-app alias or cached provider cannot reach them unadmitted
    (R26 finding 1). Shared engines keep require_grant's non-events passthrough.
    """
    if not strict_active():
        raise EventsAdmissionRequired()
    require_grant(**scope)


def strict_entry(function, *, fresh=True, request=False):
    """One registry wrapper for HTTP, services, context managers and workers."""
    if is_strict_entry(function):
        return function
    try:
        parameters = signature(function)
    except (TypeError, ValueError):
        parameters = None  # Built-in streaming closers need no addressed arguments.

    def addressed(args, kwargs):
        if parameters is None:
            return None
        values = parameters.bind_partial(*args, **kwargs).arguments
        if "event_id" in values:
            return values["event_id"]
        for name in ("event", "registration", "target"):
            value = values.get(name)
            if value is not None and hasattr(value, "_meta"):
                if value._meta.label_lower == "events.event":
                    return value.pk
                return getattr(value, "event_id", None)
        return None
    if iscoroutinefunction(function):
        @wraps(function)
        async def wrapped(*args, **kwargs):
            with strict_scope(addressed(args, kwargs), fresh=fresh, request=request):
                return await function(*args, **kwargs)
    elif isgeneratorfunction(function):
        @wraps(function)
        def wrapped(*args, **kwargs):
            iterator = function(*args, **kwargs)
            try:
                while True:
                    with strict_scope(addressed(args, kwargs), fresh=fresh, request=request):
                        try:
                            value = next(iterator)
                        except StopIteration:
                            return
                    yield value
            finally:
                with strict_scope(addressed(args, kwargs), fresh=fresh, request=request):
                    iterator.close()
    elif isgeneratorfunction(unwrap(function)):
        @contextmanager
        @wraps(function)
        def wrapped(*args, **kwargs):
            with strict_scope(addressed(args, kwargs), fresh=fresh, request=request):
                with function(*args, **kwargs) as value:
                    yield value
    else:
        @wraps(function)
        def wrapped(*args, **kwargs):
            with strict_scope(addressed(args, kwargs), fresh=fresh, request=request):
                return function(*args, **kwargs)
    return mark_strict_entry(wrapped)


def mark_strict_entry(function):
    """Record a real strict wrapper. A decorator stacked ABOVE one copies its
    ``_events_strict_entry`` attribute through functools.wraps without entering
    strict scope itself (found by fix pass 40), so membership is by identity."""
    function._events_strict_entry = True
    _STRICT.add(function)
    return function


def is_strict_entry(function):
    try:
        return function in _STRICT
    except TypeError:
        return False


# Row/envelope binding lives beside this module (file ceiling); re-exported for callers.
from .events_admission_rows import (  # noqa: E402
    instance_event_id, require_envelope, require_instance,
)
from .events_admission_scopes import grant_scope, outside_fence  # noqa: E402,F401
