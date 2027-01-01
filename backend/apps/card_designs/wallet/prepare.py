"""The Apple pass file, built and stored before any lock, under a key of its own."""
import uuid

from apps.tenant_migration.gate_runtime import boundary_tenant_write

from ..models import WalletPass
from .content import content_digest, pass_content


def pass_key(job):
    """A new key for every attempt: a worker that lost its lease can never overwrite the pass the next one issued."""
    return f"card-jobs/{job.makerspace_id}/{job.pk}/{uuid.uuid4().hex}.pkpass"


def prepare_pass(job):
    """-> (key, content digest) for `issue_from_job`, or None when it has nothing to store. A refused or lost
    issue leaves the object claimed for the released-file sweep."""
    from ..jobs import holder_kind
    from ..storage import put_bytes
    from ..stored_photo import claim_space_key
    from ..switches import wallet_on

    row = WalletPass.objects.select_related("makerspace").filter(
        pk=(job.params or {}).get("pass_id"), makerspace_id=job.makerspace_id).first()
    if row is None or row.platform != "apple":
        return None
    kind = holder_kind(job)
    card = getattr(row, kind)
    card.makerspace = row.makerspace
    if not wallet_on(kind, row.makerspace):
        return None
    content = pass_content(kind, card)
    from .apple import build_pkpass
    key = pass_key(job)
    with boundary_tenant_write(job.makerspace_id):
        claim_space_key(job.makerspace_id, key)
        put_bytes(key, build_pkpass(row, content), "application/vnd.apple.pkpass")
    return key, content_digest(content)
