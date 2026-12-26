"""End an import from a hand-carried file that nobody can finish, and remove what it made (decision 2345).

The way out when ``--retry`` keeps failing or the file is gone. No receipt is signed: no old server waits for an answer
about such a file, so the same file may be imported again afterwards, unless a receipt was signed for it since. An import
that a pairing names is stopped on the Move a space screen instead, because the old server needs the signed receipt. A
space that went live is never touched.

This server cannot see whether the old one still has the space (backend-B07-r7 F1). So whoever runs it must say where
another copy is, and the answer is kept in the audit log.
"""
import logging

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext

from apps.audit import services as audit
from apps.core.lock_order import lock_makerspace

from . import target_state
from .archive_abort import lock_archive
from .import_run_lock import import_run_lock
from .models_import_job import TenantImportJob
from .models_protocol import MigrationPairing, MigrationReceipt
from .selfhost_move_import import SelfHostImportError, import_running

Status = TenantImportJob.Status
RUNNING = (Status.MATERIALIZING, Status.FINALIZING)
OTHER_COPIES = ("old-server", "file")  # the old server still has the space, or a file of it can be imported
logger = logging.getLogger(__name__)


def is_hand_carried(job):
    """Whether no old server waits for a signed answer about this import."""
    return bool(job.run_request.get("offline")) and not MigrationPairing.objects.filter(migration_id=job.pk).exists()


def _may_end_here(job):
    """A hand-carried import, or one that ended here and was paired later: with the receipt signed, nobody waits."""
    return is_hand_carried(job) or (
        job.target_makerspace.lifecycle_state == target_state.ABORTED and MigrationReceipt.objects.filter(
            migration_id=job.pk, operation=MigrationReceipt.Operation.TARGET_ABORT, issued_here=True).exists())


def _abort_signed(job):
    """This server promised that the archive never goes live here, so its file is no other copy any more (B07-r8 F3)."""
    return MigrationReceipt.objects.filter(archive_digest=job.source_archive_digest.lower(),
                                           operation=MigrationReceipt.Operation.TARGET_ABORT, issued_here=True).exists()


def _file_refused():
    return SelfHostImportError("file_refused", gettext(
        "Nothing was deleted. This server signed the abort receipt for this file, so the same file can never be imported here "
        "again. Take the receipt to the old server: it opens the space there. When the old server has the space, run the "
        "command again with --other-copy old-server."))


def stop_offline_import(actor, job_id, confirm_slug="", other_copy=""):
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
        if other_copy == "file" and _abort_signed(job):
            raise _file_refused()
        if confirm_slug != space.slug or other_copy not in OTHER_COPIES:
            if _abort_signed(job):
                raise SelfHostImportError("confirm_needed", gettext(
                    "This deletes the unfinished space %(name)s, its files and the people who came only with it. Nothing was "
                    "deleted yet. This may be the only copy of the space. The same file cannot be imported here again, because "
                    "this server signed the abort receipt for it. First make sure that the old server still has the space: "
                    "the receipt opens it there. If it has not, do not go on. To go on, run the command again with "
                    "--confirm %(slug)s --other-copy old-server.") % {"name": space.name, "slug": space.slug})
            raise SelfHostImportError("confirm_needed", gettext(
                "This deletes the unfinished space %(name)s, its files and the people who came only with it. Nothing was "
                "deleted yet. This may be the only copy of the space. First make sure that the old server still has it, "
                "open or archived, or that you have a file of it that you can import. If neither is true, do not go on. To "
                "go on, run the command again with --confirm %(slug)s and with --other-copy old-server or --other-copy "
                "file, whichever is true.") % {"name": space.name, "slug": space.slug})
        _abort(actor, job, other_copy)
        try:
            rollback_import_objects(TenantImportJob.objects.select_related("target_makerspace", "actor").get(pk=job.pk))
            purge(space, actor)
        except Exception as exc:
            logger.exception("portable_import_stop_not_deleted")
            raise SelfHostImportError("not_deleted_yet", gettext(
                "The import is stopped, but the space is not deleted yet. The reason is in the log of the server. Run the "
                "same command again.")) from exc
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
    if not _may_end_here(job):
        raise SelfHostImportError("paired_import", gettext(
            "The old server waits for an answer about this import. Stop it on the screen: Platform, Data & recovery, "
            "Move a space."))
    if job.status in RUNNING:
        raise import_running()


@transaction.atomic
def _abort(actor, job, other_copy):
    """The same lock order as every way to go live: the archive, the space, the import."""
    lock_archive(job.source_archive_digest)
    space = lock_makerspace(job.target_makerspace_id, role="lock_only")
    locked = TenantImportJob.objects.select_for_update().get(pk=job.pk)
    locked.target_makerspace = space
    _require_stoppable(locked)
    if other_copy == "file" and _abort_signed(locked):  # signed since the first look
        raise _file_refused()
    if space.lifecycle_state != target_state.ABORTED:  # an earlier try may have got this far
        if target_state.transition_target(space.pk, target_state.IMPORTING, target_state.ABORTED) != 1:
            raise import_running()
        locked.status = Status.ABANDONED
        locked.terminal_at = locked.terminal_at or timezone.now()
        locked.save(update_fields=("status", "terminal_at", "updated_at"))
    # Every try is on record, because each one answers where the other copy is.
    audit.record(actor, "tenant_migration.import_stopped", target=locked, meta={
        "import_id": str(locked.pk), "source_archive_digest": locked.source_archive_digest, "other_copy": other_copy})
