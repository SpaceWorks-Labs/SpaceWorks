"""Account-merge dispositions for lane L6 (paid ticketing v2 and venue fees, release 2)."""

from .merge_registry_types import KEEP_ON_SHELL as K, REPOINT as R
from apps.accounts.constants import MERGE_DECISION_HISTORY_REASON, MERGE_MUTABLE_ATTRIBUTION_REASON

_MONEY = ("Who owes or paid an event charge. Stays with the account that bought, exactly like "
          "Payment.member, which validates against it.")

ROWS = (
    (K, "events.EventOrder", "buyer", _MONEY),
    (K, "events.EventOrderDue", "created_by", MERGE_DECISION_HISTORY_REASON),
    (R, "events.EventSalesSettings", "updated_by", MERGE_MUTABLE_ATTRIBUTION_REASON),
    (K, "events.EventTicketTransfer", "from_member accepted_by", MERGE_DECISION_HISTORY_REASON),
    (K, "events.EventVenueFee", "payer", _MONEY),
    (R, "events.EventVenueFee", "updated_by", MERGE_MUTABLE_ATTRIBUTION_REASON),
)
