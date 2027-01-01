"""Durable deferred notification fan-out: a request enqueues ONE job carrying ids, a Celery worker does the rest.

Recipient resolution, per-recipient rendering, preference/quiet-hour/limit checks, row creation and delivery all
live inside the decorated notification entry point. ``@deferred_fanout`` turns a call made from a web request, an
admin action or a management command into (1) one lightweight ``legacy.lifecycle`` NotificationEnvelope shell
written in the caller's transaction (ids only) and (2) an after-commit ``deliver_envelope`` task. The existing
outbox sweeper recovers a shell whose enqueue was lost to a broker outage, so the intent is as durable as the
domain write itself.

Rules the wrapper keeps:
* Eager Celery (tests, brokerless installs), the free profile (no worker) and code already running inside a Celery
  task run the function inline, so return values and test determinism are unchanged.
* Idempotency: a retried job re-runs the same function with the same ids; inner ``emit()`` calls dedupe on their
  own ``dedup_key``. A caller-supplied ``dedupe`` makes a double call create one shell.
* Ordering: shells for the same subject run in pk order (an "issued" shell blocks the "returned" shell of the
  same request), for at most ``ORDER_WAIT`` after which the later job proceeds.
* Failure is recorded on the shell (attempts, error class), retried with exponential backoff, then marked dead
  with an error log. It is never raised into the request.
"""
import importlib
import logging
from contextvars import ContextVar
from datetime import datetime, timedelta
from functools import wraps
from inspect import signature
from uuid import uuid4

from django.conf import settings
from django.db import models, transaction
from django.utils import timezone

from apps.core.lock_order import enter_pii_fence, lock_makerspaces
from apps.encryption.events_admission import EventsAdmissionRequired
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed

logger = logging.getLogger(__name__)

LEGACY_KIND = "legacy.lifecycle"
MAX_ATTEMPTS = 6
STALE_START = timedelta(minutes=15)
ORDER_WAIT = timedelta(minutes=30)
REGISTRY = {}
_in_job = ContextVar("fanout_in_job", default=False)


from .fanout_attempt import attempt, holding_shell, job_transaction, recipient_outcomes, stable_event_key as stable_event_key  # noqa: E402
from .fanout_codec import SubjectGone, _decode, _encode  # noqa: E402


def _in_worker():
    from celery import current_task
    return bool(current_task and getattr(current_task.request, "id", None))


def defer_enabled():
    """False wherever no separate worker will pick the job up (eager, free profile) or inside a worker."""
    from .mail_providers.budget_config import free_profile
    return not (_in_job.get() or _in_worker() or free_profile()
                or getattr(settings, "CELERY_TASK_ALWAYS_EAGER", False)
                or not getattr(settings, "NOTIFICATION_FANOUT_VIA_CELERY", True))


_HOPS = ("event", "order", "request", "registration", "team", "project", "assignment", "obligation", "programme",
         "series", "booking", "membership", "invitation", "campaign", "payout", "claim", "award")


def _space_of(value, depth=2):
    from apps.makerspaces.models import Makerspace
    if isinstance(value, Makerspace):
        return value
    if not isinstance(value, models.Model):
        return None
    space = getattr(value, "makerspace", None)
    if isinstance(space, Makerspace):
        return space
    space_id = getattr(value, "makerspace_id", None)
    if isinstance(space_id, int):
        return Makerspace.objects.filter(pk=space_id).first()
    if depth:
        for hop in _HOPS:
            related = getattr(value, hop, None)
            found = _space_of(related, depth - 1) if isinstance(related, models.Model) else None
            if found is not None:
                return found
    return None


def _makerspace_of(args, kwargs):
    for value in (*args, *kwargs.values()):
        found = _space_of(value)
        if found is not None:
            return found
    return None


def register(function, *, admit=None):
    """Make ``function`` runnable by a worker (done at import time, so the worker's import registers it)."""
    name = f"{function.__module__}.{function.__qualname__}"
    if admit is None:
        REGISTRY[name] = function
        return
    target_parameter = next(iter(signature(function).parameters))

    def admitted_job(*args, **kwargs):
        target = args[0] if args else kwargs[target_parameter]
        return admit(target, lambda: function(*args, **kwargs))

    REGISTRY[name] = admitted_job


def maybe_defer(function, args, kwargs, *, feature="", event="", dedupe=None, subject_index=0, space=None) -> bool:
    """Queue ``function(*args, **kwargs)`` as a durable job; False means the caller runs it inline (as before).

    Inline wherever no worker will pick it up (see ``defer_enabled``) or the arguments are not plain ids/models.
    """
    if not defer_enabled() or "<locals>" in function.__qualname__:
        return False
    name = f"{function.__module__}.{function.__qualname__}"
    try:
        owner_space = (space(*args, **kwargs) if space else None) or _makerspace_of(args, kwargs)
        if owner_space is None:
            # Platform-level calls (no tenant to queue under) run inline by design: not a fault, no traceback.
            logger.info("fanout_inline_platform", extra={"fn": name})
            return False
        key = dedupe(*args, **kwargs) if dedupe else uuid4().hex
        enqueue_job(owner_space, name, args, kwargs, feature=feature or function.__module__.split(".")[1],
                    event=event or function.__name__[:64], key=key, subject_index=subject_index)
        return True
    except EventsAdmissionRequired:
        raise
    except Exception:
        # Never lose the notification: an unserialisable call keeps the previous inline behaviour.
        logger.warning("fanout_inline_fallback", extra={"fn": name}, exc_info=True)
        return False


def deferred_fanout(*, feature="", event="", dedupe=None, subject_index=0, space=None, admit=None):
    """Decorate a notification entry point whose return value request-path callers ignore.

    ``dedupe(*args, **kwargs)`` optionally returns a stable string (event/recipient/revision); ``subject_index``
    names the positional argument whose model row orders this job against others for the same subject; ``space``
    optionally maps the call's arguments to the owning makerspace when they carry only ids. ``admit``
    runs the job under fresh authority scoped to its first argument.
    """
    def decorate(function):
        register(function, admit=admit)

        @wraps(function)
        def wrapper(*args, **kwargs):
            if maybe_defer(function, args, kwargs, feature=feature, event=event,
                           dedupe=dedupe, subject_index=subject_index, space=space):
                return None
            return function(*args, **kwargs)
        return wrapper
    return decorate


def enqueue_job(space, name, args, kwargs, *, feature, event, key, subject_index=0, inline=False):
    """Persist the shell now and choose how to start it after commit."""
    from django.contrib.contenttypes.models import ContentType
    from .models_contract import NotificationEnvelope
    subject = args[subject_index] if len(args) > subject_index else None
    subject = subject if isinstance(subject, models.Model) else None
    job = {"fn": name, "args": [_encode(item) for item in args],
           "kwargs": {k: _encode(v) for k, v in kwargs.items()},
           "state": "queued", "attempts": 0}
    with transaction.atomic():
        enter_pii_fence((space.pk,))
        lock_makerspaces((space.pk,), role="write", for_pii=True)
        envelope, created = NotificationEnvelope.objects.get_or_create(
            dedup_key=f"fanout:{name}:{key}"[:200],
            defaults=dict(
                makerspace=space, feature=feature, stream=feature, event=event or name.rsplit(".", 1)[-1][:64],
                audience="staff", source_kind=LEGACY_KIND, context={"fanout": job},
                subject_type=ContentType.objects.get_for_model(subject) if subject is not None else None,
                subject_id=str(subject.pk) if subject is not None else "", revision="1"))
        if created and inline:
            transaction.on_commit(lambda: _run_inline(envelope), robust=True)
        elif created:
            from .notification_outbox import enqueue
            transaction.on_commit(lambda: enqueue(envelope.pk), robust=True)
    return envelope


def _run_inline(envelope):
    from apps.tenant_migration.gate_runtime import http_boundary_tenant_write
    from apps.tenant_rls.context import tenant_context
    with (tenant_context(envelope.makerspace_id, label="notification_fanout.inline"),
          http_boundary_tenant_write(envelope.makerspace_id)):
        run(envelope)


def _blocked_by_earlier(envelope):
    if not envelope.subject_type_id or not envelope.subject_id:
        return False
    if timezone.now() - envelope.created_at > ORDER_WAIT:
        return False
    from .models_contract import NotificationEnvelope
    return NotificationEnvelope.objects.filter(
        source_kind=LEGACY_KIND, processed_at=None, pk__lt=envelope.pk,
        subject_type_id=envelope.subject_type_id, subject_id=envelope.subject_id,
        context__has_key="fanout").exists()


def _save(envelope, *, retry_at=None, **changes):
    """Record a job transition on the envelope as it is NOW (re-read FOR UPDATE), never from the worker's copy.

    A later write (anything but the claim that sets ``started_at``) is dropped when another attempt has taken the job
    over since: a worker that outlived STALE_START must not overwrite its successor's state."""
    from .models_contract import NotificationEnvelope
    with transaction.atomic():
        lock_makerspaces((envelope.makerspace_id,), role="write", pii_tenants=())
        row = NotificationEnvelope.objects.select_for_update(no_key=True).get(
            pk=envelope.pk, makerspace_id=envelope.makerspace_id,
        )
        current = row.context.get("fanout") or {}
        if "started_at" not in changes and current.get("started_at") != envelope.context["fanout"].get("started_at"):
            return False
        row.context = {**row.context, "fanout": {**current, **changes}}
        if changes.get("state") in {"done", "dead", "subject_gone"}:
            row.processed_at = timezone.now()
        if retry_at is not None:
            row.available_at = retry_at
        row.save(update_fields=["context", "processed_at", "available_at"])
    envelope.context, envelope.processed_at = row.context, row.processed_at
    from .operation_failure_hooks import fanout
    transaction.on_commit(lambda: fanout(envelope), robust=True)
    return True


def run(envelope):
    """Execute one stored job. Called by the notification outbox worker/sweeper (recover)."""
    from .models_contract import NotificationEnvelope
    with transaction.atomic():
        lock_makerspaces((envelope.makerspace_id,), role="write", pii_tenants=())
        locked = NotificationEnvelope.objects.select_for_update(no_key=True).get(
            pk=envelope.pk, makerspace_id=envelope.makerspace_id,
        )
        job = locked.context.get("fanout") or {}
        if locked.processed_at is not None or not job:
            return False
        started = job.get("started_at")
        if job.get("state") == "started" and started and \
                timezone.now() - datetime.fromisoformat(started) < STALE_START:
            return False
        if _blocked_by_earlier(locked):
            return False
        _save(locked, state="started", attempts=job.get("attempts", 0) + 1, started_at=timezone.now().isoformat())
    job = locked.context["fanout"]
    token = _in_job.set(True)
    try:
        try:
            importlib.import_module(job["fn"].rsplit(".", 1)[0])
            function = REGISTRY.get(job["fn"])
        except ImportError:
            function = None
        if function is None:
            _save(locked, state="dead", error="unknown_job")
            logger.error("fanout_job_unknown", extra={"fn": job["fn"], "envelope_id": locked.pk})
            return False
        args = [_decode(item) for item in job["args"]]
        kwargs = {key: _decode(item) for key, item in job["kwargs"].items()}
        with attempt(locked.pk, job) as destinations, job_transaction(function):
            with holding_shell(function, locked.pk):
                function(*args, **kwargs)
            progress = {key: value for key, value in (
                ("destinations", destinations), ("recipients", recipient_outcomes()),
            ) if value}
            if any(outcome["state"] == "retry" for outcome in destinations.values()):
                saved = _save(locked, state="failed", attempts=job["attempts"] - 1, error="SourceMigrationGateClosed",
                              retry_at=timezone.now() + ORDER_WAIT, **progress)
                if not saved:
                    transaction.set_rollback(True)
                return False
            if progress:
                progress["error"] = ""
            if not _save(locked, state="done", **progress):
                transaction.set_rollback(True)
                return False
            return True
    except SubjectGone:
        _save(locked, state="subject_gone")
        return False
    except Exception as exc:
        attempts = job["attempts"]
        if isinstance(exc, SourceMigrationGateClosed):
            # A destination freeze can outlast the delivery retry budget.
            _save(locked, state="failed", attempts=attempts - 1, error=type(exc).__name__,
                  retry_at=timezone.now() + ORDER_WAIT)
        elif attempts >= MAX_ATTEMPTS:
            _save(locked, state="dead", error=type(exc).__name__)
            logger.error("fanout_job_dead", extra={"fn": job["fn"], "envelope_id": locked.pk,
                                                    "error_class": type(exc).__name__})
        else:
            wait = timedelta(seconds=min(30 * 2 ** (attempts - 1), 1800))
            _save(locked, state="failed", error=type(exc).__name__, retry_at=timezone.now() + wait)
            logger.warning("fanout_job_failed", extra={"fn": job["fn"], "envelope_id": locked.pk,
                                                       "attempts": attempts, "error_class": type(exc).__name__})
        return False
    finally:
        _in_job.reset(token)
