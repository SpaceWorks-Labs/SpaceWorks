"""The monthly registration quota for a place taken through a hackathon application."""


def count_against_quota(event, existing):
    """Refuse (typed 409) before anything is written; True when this month already counted `existing` (decision 284)."""
    from apps.managed_hosting.extra_quota_counters import month_start
    from apps.managed_hosting.extra_quotas import check_extra_quota

    counted = existing is not None and existing.created_at >= month_start()
    check_extra_quota(event.makerspace, "event_registrations_monthly", adding=0 if counted else 1)
    return counted


def recount_on_reapply(event, row, old_status, reason_code):
    """A withdrawn place taken up again counts in the month it is used; returns the field to save."""
    from django.utils import timezone

    if reason_code != "participant_reapply" or old_status not in ("cancelled", "rejected"):
        return []
    if count_against_quota(event, row):
        return []
    row.created_at = timezone.now()
    return ["created_at"]
