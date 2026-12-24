"""Retired audit actions: nothing emits these any more, but rows already stored must stay readable.

Each entry keeps its reviewed label and metadata policy, so an old row still renders with its label
and permitted ids instead of "Unrecognized audit action". The presentation guard admits these
without an emitter and refuses one that is emitted again (move it back to a live fragment then).
The tuple is named RETIRED_ENTRIES, not ENTRIES, so the static census in
tests/events/lane_c_audit_static.py (which reads every ENTRIES) does not report them as stale.
"""

from django.utils.translation import gettext_noop

from .presentation_catalog_types import P

RETIRED_ENTRIES = (
    # Decision 2255: adding a member never changes an existing membership any more.
    P("staff.membership_updated", gettext_noop("Staff membership updated"), ("role_ids", "role_slugs")),
    # line-messages-02-r3: the notice sweep now announces as the space instead of skipping.
    P("notice.announce_skipped", gettext_noop("Pinned notice not announced: its poster can no longer manage members"),
      ("notice_id",)),
)
RETIRED_ACTIONS = frozenset(entry.action for entry in RETIRED_ENTRIES)
