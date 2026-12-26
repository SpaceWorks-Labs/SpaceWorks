"""The Apple pass file, built and stored before any lock (the job lease keeps one worker on its key)."""
from apps.tenant_migration.gate_runtime import boundary_tenant_write

from ..models import WalletPass
from .content import content_digest, pass_content


def pass_key(job):
    return f"card-jobs/{job.makerspace_id}/{job.pk}/pass.pkpass"


def prepare_pass(job):
    """-> (key, content digest) for `issue_from_job`, or None when it has nothing to store. A refused or lost
    issue leaves the object claimed for the released-file sweep."""
    from ..jobs import holder_kind
    from ..storage import put_bytes
    from ..stored_photo import claim_key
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
    with boundary_tenant_write(job.makerspace_id):
        claim_key(pass_key(job))
        put_bytes(pass_key(job), build_pkpass(row, content), "application/vnd.apple.pkpass")
    return pass_key(job), content_digest(content)
