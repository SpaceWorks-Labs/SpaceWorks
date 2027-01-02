"""Use the reader's report action for manual reads, scheduled scope for internal work.

A manual read is authorized by the reader's own action; background fan-out has no
reader, so it uses the scheduled-work eligibility instead.
"""

from django.conf import settings

from apps.accounts import rbac


def membership_history_action():
    """Opt in to the membership action declared by the growth and retention reports."""
    if getattr(settings, "MEMBERSHIP_HISTORY_REPORTS_USE_MANAGE_MEMBERS", False):
        return rbac.Action.MANAGE_MEMBERS
    return rbac.Action.VIEW_AUDIT


def report_queryset(queryset, space_id, action, *, actor=None, field="makerspace_id"):
    if actor is None:
        return rbac.scope_for_scheduled_work(queryset, makerspace_id=space_id, field=field)
    return rbac.scope_by_action(actor, action, queryset, field=field).filter(**{field: space_id})
