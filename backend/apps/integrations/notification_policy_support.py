"""Versioned readback of reviewed source policies, without granting any channel.

An absent reviewed descriptor is reported explicitly. It must never be inferred
from a category default: one category can contain private and room notices.
"""
POLICY_VERSION = 1


def required_email(category, event):
    from apps.notifications.preferences import mandatory_email, STREAM_FEATURES
    streams = {feature: stream for stream, feature in STREAM_FEATURES.items()}
    return mandatory_email(streams.get(category, category), event)


def descriptors(category, event):
    from .notification_catalog_programme_updates import DESCRIPTORS as programme
    from .notification_catalog_operations import DESCRIPTORS as operations
    from .notification_catalog_governance import DESCRIPTORS as governance
    from .notification_catalog_legacy import descriptors as legacy
    rows = programme if category == "events" else operations + governance if category == "api_access" else ()
    reviewed = [{**item} for item in rows if item["event"] == event]
    return reviewed or legacy(category, event)


def support(space, user, category, event, *, available):
    """Support and live availability are separate; neither promises provider proof."""
    from .notification_catalog_sources import event_live
    from .notification_catalog_governance import LIMIT_EVENTS
    from apps.makerspaces.platform import module_enabled
    rows = descriptors(category, event)
    media = set().union(*(set(row["media"]) for row in rows)) if rows else set()
    live = event_live(space, category, event)
    # These retained staff inbox rows precede member-inbox selection. Independent
    # operator mail likewise does not require the tenant email module.
    if category == "api_access" and event in LIMIT_EVENTS and module_enabled(space, "notifications"):
        available = set(available) | {"in_app"}
    if category == "api_access" and event in {"quota_warning", "delivery_attention_required", "fanout_dead", "evidence_cleanup_failed"}:
        available = set(available) | {"email"}
    return {"version": POLICY_VERSION, "reviewed": bool(rows),
        "channels": [{"channel": channel, "available": live and channel in available,
            "reason": "notification_source_disabled" if not live else
                "notification_channel_unavailable" if channel not in available else
                "source_and_recipient_proof_required"}
            for channel in sorted(media)],
        "reason": "" if rows else "source_support_descriptor_missing"}
