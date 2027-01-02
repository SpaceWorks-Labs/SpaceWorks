"""Keep each bulk card file under the storage limit by continuing in a further job (decision 2241).

A chunk that would take the file past the limit is left for the next job, which is queued as
this one succeeds. Every part is an ordinary job with its own download, expiry and clean-up.
"""
import hashlib
from uuid import uuid4

from django.db import transaction

from apps.audit import services as audit

from .models import CardJob
from .storage import MAX_OBJECT_BYTES

LIMIT = MAX_OBJECT_BYTES - 5 * 1024 * 1024  # room for what merging the chunks adds
CARRIED_OUT = ("split_at", "part_bytes", "rendered_cards", "revoked_skips")


class ResultTooLarge(Exception):
    """Trying again cannot work: the same cards make the same file."""


def fits(job, data):
    """True: keep this chunk. False: the job ends before it. Raises when not even one chunk fits."""
    total = job.params.get("part_bytes", 0) + len(data)
    if total <= LIMIT:
        job.params["part_bytes"] = total
        return True
    if not job.parts:
        raise ResultTooLarge
    job.params["split_at"] = job.total = job.done + job.failed
    return False


def continue_job(job):
    """Inside the transaction that finishes `job`: queue the cards it left."""
    start = job.params.get("split_at")
    if start is None:
        return None
    CardJob.objects.filter(pk=job.pk).update(total=start)
    params = {name: value for name, value in job.params.items() if name not in CARRIED_OUT}
    if params.get("receipts_on_success"):
        params["print_receipt_namespace"] = uuid4().hex
    rest = job.targets[start:]
    follow = CardJob.objects.create(
        makerspace=job.makerspace, kind=job.kind, scope=job.scope, scope_id=job.scope_id,
        requested_by=job.requested_by, params=params, targets=rest, total=len(rest),
        idempotency_key=hashlib.sha256(f"{job.idempotency_key}:{job.pk}".encode()).hexdigest())
    audit.record(None, "card_job.queued", makerspace=job.makerspace, target=follow,
                 meta={"job_id": follow.pk, "kind": follow.kind, "count": len(rest), "scope": follow.scope})
    from .tasks import dispatch
    transaction.on_commit(lambda: dispatch(follow.pk), robust=True)
    return follow
