"""End an import from a hand-carried file that nobody can finish, and remove what it made (decision 2345).

The way out when ``--retry`` keeps failing or the file is gone. No receipt is signed: no old server waits for an answer
about such a file, so the same file may be imported again afterwards. An import that a pairing names is stopped on the
Move a space screen instead, because the old server needs the signed receipt. A space that went live is never touched.
"""
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext

from apps.audit import services as audit
from apps.core.lock_order import lock_makerspace

from . import target_state
from .archive_abort import lock_archive
from .import_run_lock import import_run_lock
from .models_import_job import TenantImportJob
from .models_protocol import MigrationPairing
from .selfhost_move_import import SelfHostImportError, import_running

Status = TenantImportJob.Status
RUNNING = (Status.MATERIALIZING, Status.FINALIZING)


def is_hand_carried(job):
    """Whether no old server waits for a signed answer about this import."""
    return bool(job.run_request.get("offline")) and not MigrationPairing.objects.filter(migration_id=job.pk).exists()


def stop_offline_import(actor, job_id, confirm_slug=""):
    """Abort the import, delete its space, files and people. Runs again safely if the deletion was interrupted."""
    from apps.makerspaces.lifecycle_purge import purge

    from .object_import import rollback_import_objects
    from .services_import_job import _require_superadmin

    _require_superadmin(actor)
    with import_run_lock(job_id) as lock:
        if not lock.acquired:
            raise import_running()
        job = TenantImportJob.objects.select_related("target_makerspace").filter(pk=job_id).first()
        _require_stoppable(job)
        space = job.target_makerspace
        if confirm_slug != space.slug:
            raise SelfHostImportError("confirm_needed", gettext(
                "This deletes the unfinished space %(name)s, its files and the people who came only with it. Nothing was "
                "deleted yet. To go on, run the command again with --confirm %(slug)s") % {
                    "name": space.name, "slug": space.slug})
        _abort(actor, job)
        rollback_import_objects(TenantImportJob.objects.select_related("target_makerspace", "actor").get(pk=job.pk))
        purge(space, actor)
    return space


def _require_stoppable(job):
    if job is None:
        raise SelfHostImportError("not_found", gettext("No import with this number exists on this server."))
    if job.target_makerspace is None:
        raise SelfHostImportError("nothing_to_stop", gettext(
            "This import created no space, so there is nothing to remove. Run the import again."))
    if job.target_makerspace.lifecycle_state not in (target_state.IMPORTING, target_state.ABORTED):
        raise SelfHostImportError("already_live", gettext(
            "This space was switched on, so it is not an unfinished import. Nothing was changed."))
    if not is_hand_carried(job):
        raise SelfHostImportError("paired_import", gettext(
            "The old server waits for an answer about this import. Stop it on the screen: Platform, Data & recovery, "
            "Move a space."))
    if job.status in RUNNING:
        raise import_running()


@transaction.atomic
def _abort(actor, job):
    """The same lock order as every way to go live: the archive, the space, the import."""
    lock_archive(job.source_archive_digest)
    space = lock_makerspace(job.target_makerspace_id, role="lock_only")
    locked = TenantImportJob.objects.select_for_update().get(pk=job.pk)
    locked.target_makerspace = space
    _require_stoppable(locked)
    if space.lifecycle_state == target_state.ABORTED:
        return  # an earlier try got this far
    if target_state.transition_target(space.pk, target_state.IMPORTING, target_state.ABORTED) != 1:
        raise import_running()
    locked.status = Status.ABANDONED
    locked.terminal_at = locked.terminal_at or timezone.now()
    locked.save(update_fields=("status", "terminal_at", "updated_at"))
    audit.record(actor, "tenant_migration.import_stopped", target=locked, meta={
        "import_id": str(locked.pk), "source_archive_digest": locked.source_archive_digest})
