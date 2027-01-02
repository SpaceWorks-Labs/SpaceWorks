"""Publish grants only after the shared live source/capability admission."""
from contextlib import contextmanager
from functools import wraps

from contextvars import ContextVar

from apps.encryption.events_admission import (
    clear_grant, current_grant, effective_grant, grant_scope, has_request_holder, issue_grant, own_grant_active, publish_request_grant,
    request_grant_covers, strict_active, strict_scope,
)

_admitting = ContextVar("events_admission_in_progress", default=False)


@contextmanager
def admitting():
    """An admission's own revalidation never publishes a nested read admission."""
    token = _admitting.set(True)
    try:
        yield
    finally:
        _admitting.reset(token)


def publish_authority_read(actor, event, permission, scope, *, standing=None):
    """Publish the request's private-read admission once ``standing`` (default: the event permission) holds."""
    if (not strict_active() or not has_request_holder() or _admitting.get() or actor is None
            or own_grant_active() or request_grant_covers(event.pk)):
        return
    from . import event_authority
    from .services_capabilities import admit_capabilities
    from .services_preflight import fresh_actor

    if standing is None:
        def standing(fresh):
            event_authority.require(fresh_actor(actor), fresh, permission, **scope)
    with grant_scope():
        admit_capabilities(event, "services_capabilities.authority_read", actor=actor, revalidate=standing)
        publish_request_grant(effective_grant())  # just issued; no addressed-event check here


@contextmanager
def standing_read(actor, event, permission, **scope):
    """Hold a live read admission for ``event`` across a block that runs BEFORE its own boundary.

    A fresh command scope has no request holder, so the pre-boundary authority check
    publishes nothing there and any private read (key preparation, a cold DEK) would run
    unadmitted. This runs the same live admission as ``publish_authority_read`` (fresh
    actor, the authority itself, the events module) and keeps its grant only for the
    block. It is skipped when a live grant already covers the event, and it never widens
    what an unadmitted path may read: no standing, no grant.
    """
    grant = effective_grant() if strict_active() else None
    covered = (grant is not None and grant.scope.active and grant.lease.active and event.pk in grant.events)
    if not strict_active() or actor is None or covered or _admitting.get():
        yield
        return
    from . import event_authority
    from .services_capabilities import admit_capabilities
    from .services_preflight import fresh_actor

    def standing(fresh):
        event_authority.require(fresh_actor(actor), fresh, permission, **scope)

    with grant_scope():
        admit_capabilities(event, "services_capabilities.authority_read", actor=actor, revalidate=standing)
        yield


def admitted(target, command, *, actor=None, context=None):
    if not strict_active():
        return
    from .models import Event, EventSeries
    from .programme_locks import event_scopes
    from .services_capabilities import COMMAND_CAPABILITIES
    context = context or {}
    events = (tuple(Event.objects.filter(series_id=target.pk).values_list("pk", flat=True))
              if isinstance(target, EventSeries) else (target.pk,))
    tenants, accounts = {target.makerspace_id}, set()
    for event_id in events:
        ts, ac = event_scopes(event_id=event_id)
        tenants.update(ts)
        accounts.update(ac)
    for name in ("actor", "member"):
        person = context.get(name)
        if person is not None:
            accounts.add(person.pk)
    if actor is not None:
        accounts.add(actor.pk)
    subject, members = context.get("subject"), None
    if subject is not None:
        accounts.add(subject.owner_member_id)
        # R26 finding 2: an owner-subject command opens only its owner's rows.
        members = (subject.owner_member_id,)
        # StageResponseSubject uses its closed string kind; AnswerSubject uses an enum.
        subject = (getattr(subject.kind, "value", subject.kind), subject.subject_id, subject.owner_member_id)
    elif context.get("owner_member_id") is not None:
        members = (context["owner_member_id"],)
        accounts.add(members[0])
        subject = (command, target._meta.label_lower, target.pk, members[0])
    else:
        subject = (command, target._meta.label_lower, target.pk)
    if members is not None and context.get("read_only"):
        accounts = set(members)
    subject = context.get("read_subject", subject)
    issue_grant(event_ids=events, tenant_ids=tenants, account_ids=accounts - {None},
                subject=subject, capabilities=COMMAND_CAPABILITIES[command], members=members)


def declare_private_scope(event_ids, tenant_ids, account_ids):
    """The canonical boundary may extend only its admitted metadata declaration."""
    if not strict_active():
        return
    grant = current_grant()
    issue_grant(event_ids=event_ids, tenant_ids=tenant_ids, account_ids=account_ids,
                subject=grant.subject, capabilities=grant.capabilities, members=grant.members)


def boundary_scope(function):
    @contextmanager
    @wraps(function)
    def wrapped(*args, **kwargs):
        with strict_scope(), grant_scope():
            with function(*args, **kwargs) as value:
                yield value
    from apps.encryption.events_admission import mark_strict_entry
    return mark_strict_entry(wrapped)
