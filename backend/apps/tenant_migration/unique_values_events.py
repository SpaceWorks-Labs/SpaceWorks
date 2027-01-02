"""Event access-code uniqueness follows target-owned credential reconstruction."""

from .unique_values_policy import REMAP, NULL, _policy


# EventStaffGrant partial unique keys and EventStaffGrantInvite.token_digest need no
# materialization rule: both entire models are DROP, so no source credential is inserted.
EVENT_UNIQUE_RULES = {
    ("events.EventOrder", "event_one_pending_series_pass"): _policy(
        REMAP, "The pending pass is unique for its remapped series and buyer; the series maps to a new target row.",
    ),
    ("events.EventCertificateArtwork", "field:object_key"): _policy(
        REMAP,
        "Artwork row keys and issuance snapshots follow the collision-safe object manifest.",
    ),
    ("events.EventBroadcastDelivery", "field:outbox"): _policy(
        NULL, "The source outbox relation is omitted and reconstructed as null."),
    ("events.EventInvite", "event_invite_unique_code"): _policy(
        REMAP,
        "The event FK is remapped and the source code digest is replaced; the "
        "imported invitation is revoked before it can grant target admission.",
    ),
    ("events.EventPromoCode", "event_promo_unique_code"): _policy(
        REMAP,
        "The event FK is remapped and the source code digest is replaced; the "
        "imported promotion is revoked before it can grant target discounts.",
    ),
}
