"""Private object keys owned by a space's application files (decisions 989/990), for purge and moves.

Canonical (travels in a backup and a tenant dump): the final object of an attached file whose application is retained
by an import (open applications are dropped by it, see `target_projection_rows`). Coordination only (purge): every
other final object and the staged copy behind any of them.
"""
OPEN_STATES = ("requested", "invited", "awaiting_vouches", "changes_requested", "accepted_awaiting_form", "held")


def collect_application_file_keys(makerspace, add, *, include_coordination=True):
    from apps.evidence.storage import staging_key
    from apps.makerspaces.models import MembershipApplicationFile

    rows = MembershipApplicationFile.objects.filter(makerspace=makerspace)
    if not include_coordination:
        rows = rows.filter(state="attached").exclude(request__state__in=OPEN_STATES)
    for key in rows.values_list("object_key", flat=True):
        add(key)
        if include_coordination:
            add(staging_key(key))
