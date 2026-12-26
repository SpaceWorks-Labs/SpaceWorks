"""The monthly registration quota for a place taken through a hackathon application."""


def count_against_quota(event, existing):
    """Refuse (typed 409) before anything is written; True when this month already counted `existing` (decision 284)."""
    from apps.managed_hosting.extra_quota_counters import month_start
    from apps.managed_hosting.extra_quotas import check_extra_quota

    counted = existing is not None and existing.created_at >= month_start()
    check_extra_quota(event.makerspace, "event_registrations_monthly", adding=0 if counted else 1)
    return counted
