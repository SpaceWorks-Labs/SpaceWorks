"""Round 24B shard 11 (decisions 627, 760, 996): operations / donations stamps are ELAPSED instants of the call clock.

* ``services_qr_assets.mark_batch_printed``  ``printed_at`` of a draft QR batch;  ``donations.settlement.mark_gift``  ``cancelled_at`` of a gift whose payment failed
* ``cloud_jobs.journal.finish_tick``         ``finished_at`` of the scheduler tick;  ``check_token``  ``heartbeat_at`` of the running task row
"""
from decimal import Decimal
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.round11_r24b_world_census_D04 import DAY, fill, key, mk_world, reread, stamps


def batch(case, end):
    from apps.operations.models import QrPrintBatch
    world = mk_world(case)
    row = fill(QrPrintBatch, world.ctx, makerspace=world.space, status="draft")
    row.actor = world.actor
    return row


def gift(case, end):
    from apps.payments.models import Donation
    world = mk_world(case)
    return fill(Donation, world.ctx, makerspace=world.space, amount=Decimal("5"), currency="usd", status="pending", donor=world.member)


def tick(case, end):
    from apps.operations.models_cloud_jobs import CloudTickRun
    return fill(CloudTickRun, {}, started_at=end - 9 * DAY)


def running(case, end):
    from apps.operations.models_cloud_jobs import CloudTaskState
    return fill(CloudTaskState, {}, key="r24b-" + uuid4().hex[:12], token=uuid4(), generation=3, status="running",
                last_attempt_at=case.now, heartbeat_at=case.now)


def _tick(invoke, row, at):
    invoke(row, {"elapsed_seconds": 1, "completed": 1, "deferred": 0, "failed": 0}, False)


_Q, _D, _J = "operations.services_qr_assets", "payments.donations.settlement", "operations.cloud_jobs.journal"
_OPS = "apps.operations.models_cloud_jobs."
CASES = {
    key(_Q, "mark_batch_printed"): stamps(key(_Q, "mark_batch_printed"), batch, lambda invoke, row, at: invoke(row.actor, row),
                                          reread("apps.operations.models.QrPrintBatch", "printed_at")),
    key(_D, "mark_gift"): stamps(key(_D, "mark_gift"), gift, lambda invoke, row, at: invoke(row.pk, "failed"),
                                 reread("apps.payments.models.Donation", "cancelled_at")),
    key(_J, "finish_tick"): stamps(key(_J, "finish_tick"), tick, _tick, reread(_OPS + "CloudTickRun", "finished_at")),
    key(_J, "check_token"): stamps(key(_J, "check_token"), running, lambda invoke, row, at: invoke(row, NS(check=lambda: None)),
                                   reread(_OPS + "CloudTaskState", "heartbeat_at")),
}
DATABASE_CASES = set(CASES)
