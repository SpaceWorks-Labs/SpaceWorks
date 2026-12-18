"""Account-merge dispositions for the L15 pricing kernel models (release 2)."""

from .merge_registry_types import KEEP_ON_SHELL as K, REPOINT as R
from apps.accounts.constants import MERGE_MUTABLE_ATTRIBUTION_REASON


ROWS = (
    (K, "payments.LoanFeeWaiver", "created_by", "Append-only waiver evidence (DB-guarded); actor_ids_for follows the alias."),
    (R, "payments.PriceDiscount", "created_by", MERGE_MUTABLE_ATTRIBUTION_REASON),
    (R, "payments.PriceDiscount", "member", "A one-member discount follows the person to the survivor."),
    (R, "payments.PriceOverride", "updated_by", MERGE_MUTABLE_ATTRIBUTION_REASON),
    (R, "payments.PricingDefault", "updated_by", MERGE_MUTABLE_ATTRIBUTION_REASON),
)
