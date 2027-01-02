"""A space export carries names, emails and phones, so a platform superadmin needs an open window.

The same check every other personal-data surface uses (``accounts.pii_presentation``, decisions
#111 Q12 and 2216). It runs when an export is listed, read, requested, built and downloaded: the
archive is a file, so the response masking that protects JSON never sees it. The space's own staff
are not platform superadmins and are decided by RBAC alone.
"""

from django.db import transaction
from django.utils.translation import gettext
from rest_framework.exceptions import PermissionDenied

from apps.accounts import rbac
from apps.accounts.pii_presentation import pii_visible, require_pii_access
from apps.audit import services as audit
from apps.core.lock_order import lock_makerspaces
from apps.makerspaces.member_unit_scope import is_narrowed


def record_refusal(actor, makerspace, stage, target=None, code="pii_access_required"):
    with transaction.atomic():
        lock_makerspaces((makerspace.pk,), role="write")
        audit.record(actor, "data_export.refused", makerspace=makerspace, target=target or makerspace,
                     meta={"stage": stage, "code": code})


def require_export_window(actor, makerspace, stage, target=None):
    """Refuse with ``pii_access_required`` and leave an audit row of the attempt."""
    try:
        require_pii_access(actor, makerspace.pk)
    except PermissionDenied:
        record_refusal(actor, makerspace, stage, target)
        raise


class ExportWindowClosed(RuntimeError):
    """The requester lost the window, or the whole-space role, while the job waited for a worker."""


def _limited(user, makerspace_id):
    """Decision 2240: a space export needs a whole-space role, also when the limit came after the request."""
    return is_narrowed(user, makerspace_id, rbac.Action.MANAGE_MAKERSPACE)


def require_requester_window(job):
    """Run before the worker reads a row, so a refused job stores no file."""
    if not pii_visible(job.requested_by, job.makerspace_id):
        raise ExportWindowClosed(gettext("Open personal data access for this space first."))
    if _limited(job.requested_by, job.makerspace_id):
        raise ExportWindowClosed(gettext("The person who asked for this export is now limited to one part of the space."))


def _download_refusal(user, makerspace_id):
    from apps.operations.cloud_jobs.authority import allowed

    # A lost role comes first: `pii_visible` limits only a superadmin, so it says yes to somebody who no longer is one.
    if not allowed(user, rbac.Action.MANAGE_MAKERSPACE, makerspace_id):
        return "requester_authority_changed"
    if _limited(user, makerspace_id):
        return "unit_scope_forbids"
    return "" if pii_visible(user, makerspace_id) else "pii_access_required"


def download_refused(job):
    """Re-check the person the anonymous one-use link was issued to; audit a refusal.

    A tenant-move archive is sealed to its destination and carries its own disclosure approval.
    """
    from apps.tenant_migration.gate_runtime import http_boundary_tenant_write

    if job.fidelity != "REDACTED":
        return False
    code = _download_refusal(job.download_issued_to, job.makerspace_id)
    if not code:
        return False
    with http_boundary_tenant_write(job.makerspace_id):
        record_refusal(job.download_issued_to, job.makerspace, "download", job, code=code)
    return True
