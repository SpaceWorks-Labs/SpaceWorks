"""Audit presentation for interactive account merges (decision #65; lane U-C).

Never a code, an identifier or an address: only the proof method, the source account id
(a shell after the merge), counts per disposition and the role slugs gained.
"""

from django.utils.translation import gettext_noop
from .presentation_catalog_types import P

ENTRIES = (
    P("account.merge_started", gettext_noop("Account link started"), ("method",)),
    P("account.merge_proved", gettext_noop("Account link proof accepted"), ("method",)),
    P("account.merge_proof_failed", gettext_noop("Account link proof rejected"), ("method", "attempts")),
    P("account.merge_cancelled", gettext_noop("Account link cancelled"), ("method",)),
    P("account.merged", gettext_noop("Accounts linked into one"),
      ("proof_method", "source_id", "record_id", "counts", "roles_gained", "authority_withheld", "grace_opened")),
    P("membership.account_merged", gettext_noop("Member's access moved to their linked account"),
      ("source_id", "record_id", "record_types")),
)
