from inspect import signature

from celery import Task
from django.apps import apps
from django.db import DatabaseError

from apps.tenant_migration.gate_locks import unscoped_writer_shared_boundary
from apps.tenant_migration.gate_policy import (
    TASK_EXEMPTIONS,
    TASK_INTERNAL_PARTICIPANTS,
    TASK_TENANT_RESOLVERS,
)
from apps.tenant_migration.gate_runtime import boundary_tenant_write
from apps.backup.capture_managers import every_row
from apps.operations.sweep_isolation import SweepRunFailed


class DeploymentRecoveryTaskBlocked(RuntimeError):
    """A task invocation refused before it can resolve any target rows."""


def _require_normal_recovery_mode():
    from apps.backup.models import DeploymentRecoveryState

    try:
        mode = DeploymentRecoveryState.objects.filter(pk=1).values_list("mode", flat=True).first()
    except DatabaseError:
        raise DeploymentRecoveryTaskBlocked("Deployment recovery state is unreadable.") from None
    if mode != DeploymentRecoveryState.Mode.NORMAL:
        raise DeploymentRecoveryTaskBlocked("Deployment recovery mode blocks background work.")


class TenantGateTask(Task):
    """Default Celery boundary: drain before closure and refuse after closure."""

    abstract = True
    # Its own report (`sweep_isolation.report`) goes to error tracking once a day, not on every run.
    throws = (SweepRunFailed,)

    def __call__(self, *args, **kwargs):
        _require_normal_recovery_mode()
        from apps.integrations.notification_cutover import boundary
        from apps.makerspaces.servability import admit_superadmin, request_scope
        from apps.space_controls.superadmin_bypass import for_task, scope
        # #195: a job queued by a confirmed superadmin action keeps that actor's bypass, and
        # reaches a paused space like the request that queued it.
        bypass = for_task(self.request, self.name)
        with boundary(), request_scope(), scope(bypass):
            if bypass is not None:
                admit_superadmin(bypass.actor)
            return self._dispatch(*args, **kwargs)

    def _dispatch(self, *args, **kwargs):
        from apps.operations.cloud_runtime import managed, writer, check
        if managed():
            with writer("worker"):
                from apps.operations.cloud_jobs.full_progress import invoke
                return invoke(self.name, lambda: self._run_once(*args, **kwargs))
        check()
        return self._run_once(*args, **kwargs)

    def _run_once(self, *args, **kwargs):
        from apps.operations.sweep_isolation import fails_once
        # Outside the tenant boundaries: what the other rows wrote is kept. A job run inside the request that
        # queued it (no broker) never fails that request.
        with fails_once(raising=not self.request.is_eager):
            return self._call_scoped(*args, **kwargs)

    def _call_scoped(self, *args, **kwargs):
        if self.name == "apps.operations.cloud_jobs.diagnostics.installer_roundtrip":
            import re
            if len(args) != 1 or kwargs or not isinstance(args[0], str) or not re.fullmatch(r"[0-9a-f]{32}", args[0]):
                raise ValueError("Installer diagnostic invocation is invalid.")
            # No tenant/business effect. The outer managed writer admission is
            # still mandatory; the task itself writes only a 60-second cache ack.
            return super().__call__(*args, **kwargs)
        resolver = TASK_TENANT_RESOLVERS.get(self.name)
        if self.name in TASK_EXEMPTIONS:
            return super().__call__(*args, **kwargs)
        if self.name in TASK_INTERNAL_PARTICIPANTS:
            return super().__call__(*args, **kwargs)
        if resolver is not None:
            makerspace_id = _resolve_makerspace_id(resolver, self.run, args, kwargs)
            if makerspace_id is None:
                return super().__call__(*args, **kwargs)
            with boundary_tenant_write(makerspace_id):
                return super().__call__(*args, **kwargs)
        with unscoped_writer_shared_boundary():
            return super().__call__(*args, **kwargs)


def _resolve_makerspace_id(resolver, run, args, kwargs):
    model_label, position, field = resolver
    # Bind to the actual task signature so malformed calls fail before dispatch
    # and keyword invocations use the same owner as positional ones.
    task_signature = signature(run)
    parameter = tuple(task_signature.parameters)[position]
    bound = task_signature.bind(*args, **kwargs)
    object_id = bound.arguments.get(parameter)
    if object_id is None:
        raise TypeError(f"Tenant-resolved tasks require a value for {parameter}.")
    return (
        every_row(apps.get_model(model_label)).filter(pk=object_id)
        .values_list(field, flat=True)
        .first()
    )
