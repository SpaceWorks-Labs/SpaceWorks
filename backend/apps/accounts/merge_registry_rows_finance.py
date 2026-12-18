"""Account-merge dispositions for the L5 money, tax and finance-ledger models (release 2).

Money evidence (ledger entries, claims, maker-checker confirmations, opening balances) is
immutable history like ``payments.Payment``; settings and mutable attribution move.
"""

from .merge_registry_types import KEEP_ON_SHELL as K, REPOINT as R
from apps.accounts.constants import MERGE_MUTABLE_ATTRIBUTION_REASON

_HISTORY = "Immutable money evidence; actor_ids_for follows the alias."

ROWS = (
    (R, "payments.EventFinanceBudget", "set_by", MERGE_MUTABLE_ATTRIBUTION_REASON),
    (K, "payments.LedgerEntry", "created_by voided_by", _HISTORY),
    (R, "payments.MakerspaceTaxSettings", "updated_by", MERGE_MUTABLE_ATTRIBUTION_REASON),
    (K, "payments.OpeningBalance", "set_by", _HISTORY),
    (R, "payments.PaymentCaptureFlag", "resolved_by", MERGE_MUTABLE_ATTRIBUTION_REASON),
    (K, "payments.PaymentClaim", "claimant decided_by", _HISTORY),
    (R, "payments.PaymentPayLink", "created_by", MERGE_MUTABLE_ATTRIBUTION_REASON),
    (K, "payments.SettlementConfirmation", "decided_by proposed_by", _HISTORY),
)
