"""Decision 980 (COMP-4): ids, kinds, counts and flags only; never a notice's text or a lost item's description."""

from django.utils.translation import gettext_noop
from .presentation_catalog_types import P

ENTRIES = (
    P("notice.posted", gettext_noop("Space notice posted"),
      ("notice_id", "audience", "pinned", "starts_at", "ends_at")),
    P("notice.updated", gettext_noop("Space notice changed"), ("notice_id", "fields")),
    P("notice.removed", gettext_noop("Space notice removed"), ("notice_id",)),
    P("notice.image_set", gettext_noop("Space notice picture attached"), ("notice_id", "asset_id")),
    P("notice.image_cleared", gettext_noop("Space notice picture removed"), ("notice_id", "asset_id")),
    P("notice.dismissed", gettext_noop("Space notice dismissed by a member"), ("notice_id",)),
    P("notice.announced", gettext_noop("Pinned notice announced to members"), ("notice_id", "recipient_count")),
    P("membership.freeze_started", gettext_noop("Membership paused"),
      ("membership_id", "term_id", "freeze_id", "resume_at", "by_member")),
    P("membership.freeze_ended", gettext_noop("Membership resumed"),
      ("membership_id", "freeze_id", "shifted_seconds", "term_ids", "automatic")),
    P("lost_found.logged", gettext_noop("Lost-and-found item logged"), ("item_id", "found_on")),
    P("lost_found.updated", gettext_noop("Lost-and-found item changed"), ("item_id", "fields")),
    P("lost_found.claim_requested", gettext_noop("Lost-and-found claim requested"), ("item_id",)),
    P("lost_found.claimed", gettext_noop("Lost-and-found item handed over"), ("item_id", "to_member")),
    P("lost_found.claim_declined", gettext_noop("Lost-and-found claim declined"), ("item_id",)),
    P("lost_found.disposed", gettext_noop("Lost-and-found item disposed of"), ("item_id",)),
)
