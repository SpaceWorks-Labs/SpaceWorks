"""Which accounts here an archived person may be linked to (backend-B07-r8 F2).

A link gives the person's memberships, history and, with ``grant_staff_roles``, staff roles to an account here. A
closed, erased or retired account, a merged one or a dump stub cannot sign in, so a space linked to it could arrive
without a working manager, and an erased account is never erased again. The decision (console and file) and the run
ask the same question here.
"""
from django.utils.translation import gettext

from .insertion_errors import IdentityResolutionError


def linkable_accounts(ids):
    """``{pk: is_walk_in}`` of the given accounts that are live person accounts here."""
    from apps.accounts.models import User
    from apps.accounts.staff_identity import person_q

    return dict(User._base_manager.filter(
        person_q(), pk__in=list(ids), retired_at__isnull=True, merged_into__isnull=True,
        deletion_requested_at__isnull=True, account_purged_at__isnull=True, is_tenant_dump_stub=False,
    ).values_list("pk", "is_walk_in"))


def link_refusals(decisions):
    """Archived ids, in number order, whose link names an account here that cannot take them: not a live person's
    account, or a walk-in record given staff roles (``grant_staff_role`` never allows that)."""
    links = {str(item["source_user_id"]): item for item in decisions if item.get("target_user_id")}
    if not links:
        return []
    live = linkable_accounts({item["target_user_id"] for item in links.values()})
    refused = [number for number, item in links.items() if item["target_user_id"] not in live
               or (item.get("grant_staff_roles") and live[item["target_user_id"]])]
    return sorted(refused, key=lambda number: (len(number), number))


def refuse_unlinkable(target, decision):
    """The same question at the run, for the locked account row."""
    from apps.accounts.staff_identity import is_person

    if (target is None or not is_person(target) or target.retired_at or target.merged_into_id
            or target.deletion_requested_at or target.account_purged_at or target.is_tenant_dump_stub):
        raise IdentityResolutionError(gettext(
            "Account %(account)s here is closed, erased or not a person's account, so nobody can be linked to it. "
            "Choose another account or add the person as a walk-in.") % {"account": decision.target_user_id})
    if decision.grant_staff_roles and target.is_walk_in:
        raise IdentityResolutionError(gettext(
            "Account %(account)s here is a walk-in record, which cannot hold staff roles. Link a person's account "
            "or leave the staff roles out.") % {"account": decision.target_user_id})
