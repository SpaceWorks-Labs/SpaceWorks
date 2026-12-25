"""A server never holds the same moved space twice (decision 2340).

The same space is the same archive, or another export of the same source space. Asked early, so that
nothing is copied or created for nothing, and once more under the lock when the import is claimed.
"""
import hashlib

from django.db.models import Q
from django.utils.translation import gettext

from . import target_state
from .models_import_job import TenantImportJob
from .models_protocol import MigrationPairing
from .protocol_errors import TransitionConflictError

Status = TenantImportJob.Status
UNFINISHED, HERE = "unfinished", "here"


class SecondCopyError(TransitionConflictError):
    def __init__(self, code, detail):
        self.code = code
        super().__init__(detail)


def source_lock_key(job):
    """What ``lock_archive`` holds for the source space, so two exports of it cannot start together."""
    return hashlib.sha256(f"{job.source_deployment_id}:{job.source_makerspace_id}".encode()).hexdigest()


def refuse_second_copy(digest, *, job=None):
    """``job`` is the import that asks; before one exists, only the archive can be compared."""
    same = Q(source_archive_digest=digest.lower())
    if job is not None and job.source_deployment_id and job.source_makerspace_id:
        same |= Q(source_deployment_id=job.source_deployment_id, source_makerspace_id=job.source_makerspace_id)
    others = TenantImportJob.objects.filter(same).select_related("target_makerspace").order_by("created_at")
    if job is not None:
        others = others.exclude(pk=job.pk)
    for other in others:
        state = copy_state(other)
        if state is not None:
            raise _refusal(state, other, digest)


def copy_state(other):
    """None: this import left nothing that could become, or is, a second copy."""
    target = other.target_makerspace
    if target is None:
        return UNFINISHED if other.status in (Status.MATERIALIZING, Status.FINALIZING) else None
    if target.lifecycle_state == target_state.ABORTED:
        return None
    return UNFINISHED if target.lifecycle_state == target_state.IMPORTING else HERE


def _refusal(state, other, digest):
    from .offline_stop import is_hand_carried  # it needs selfhost_move_import, which needs this module

    if state == HERE:
        return SecondCopyError("already_imported", gettext(
            "This space is already on this server: %(name)s (/%(slug)s), import %(job)s. Nothing was imported. "
            "To import it again, archive that space and delete it for good first.") % {
                "name": other.target_makerspace.name, "slug": other.target_makerspace.slug, "job": other.pk})
    if other.status == Status.ABANDONED and not is_hand_carried(other):
        return SecondCopyError("import_unfinished", gettext(
            "An import of this space was given up, but its space is still here: %(name)s (/%(slug)s), import %(job)s. "
            "Nothing was imported. Stop that import for good first: Platform, Data & recovery, Move a space.") % {
                "name": other.target_makerspace.name, "slug": other.target_makerspace.slug, "job": other.pk})
    if MigrationPairing.objects.filter(migration_id=other.pk).exists() and other.status == Status.COMPLETED:
        return SecondCopyError("import_unfinished", gettext(
            "This space was imported here and waits for the switch-over: import %(job)s. Nothing new was imported. "
            "Finish it, or stop it for good, on the screen: Platform, Data & recovery, Move a space.") % {"job": other.pk})
    file = "<file>" if other.source_archive_digest == digest.lower() else gettext("<the file of that import>")
    text = gettext(
        "An import of this space is running or stopped halfway: number %(job)s. Nothing new was imported. "
        "Wait 15 minutes. If it has not finished, go on with it: %(command)s") % {
            "job": other.pk, "command": f"bash scripts/move-space.sh import {file} "
                                        f"--sha256 {other.source_archive_digest[:16]} --retry {other.pk}"}
    if other.target_makerspace is not None:
        way_out = gettext("on the screen: Platform, Data & recovery, Move a space") if not is_hand_carried(other) else (
            f"bash scripts/move-space.sh stop {other.pk}")
        text += "\n" + gettext(
            "If the file is gone, the import fails every time or you do not want it any more, stop it for good: "
            "%(way_out)s") % {"way_out": way_out}
    return SecondCopyError("import_unfinished", text)
