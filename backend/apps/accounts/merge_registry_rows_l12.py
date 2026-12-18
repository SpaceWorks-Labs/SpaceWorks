"""Account-merge dispositions for lane L12 (machines and loans depth, release 2)."""

from .merge_registry_types import REPOINT as R, UNIQUE_RESOLVE as U
from apps.accounts.constants import MERGE_MUTABLE_ATTRIBUTION_REASON


ROWS = (
    (U, "hardware_requests.LoanWaitlistEntry", "user",
     "One live waitlist place per person and item; survivor wins, the loser's place stays on the shell."),
    (R, "procurement.Vendor", "created_by", MERGE_MUTABLE_ATTRIBUTION_REASON),
    (R, "machines.MachineJobBatch", "started_by", MERGE_MUTABLE_ATTRIBUTION_REASON),
    (R, "machines.MachineDowntime", "started_by ended_by", MERGE_MUTABLE_ATTRIBUTION_REASON),
    (R, "maintenance.WorkOrder", "assignee created_by closed_by", MERGE_MUTABLE_ATTRIBUTION_REASON),
)
