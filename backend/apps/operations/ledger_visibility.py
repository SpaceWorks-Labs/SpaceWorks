"""What one reader of the loans ledger may see, decided in one place for rows, search and sort."""
from django.db.models import Q

from apps.accounts.pii_access import active_grants
from apps.accounts.platform_authority import is_platform_superadmin
from apps.accounts.rbac import Action
from apps.makerspaces.member_unit_scope import narrow_user_queryset


def in_unit_rows(queryset, viewer, makerspace_id):
    """Decision 2204: a unit-limited reader's ledger holds only their members' loans.

    The all-spaces ledger is superadmin-only, and a superadmin is never unit-limited.
    """
    if viewer is None or makerspace_id is None:
        return queryset
    return narrow_user_queryset(queryset, viewer, makerspace_id, "request__requester_id", Action.VIEW_INVENTORY)


def visible_holder_q(viewer):
    """Rows whose borrower `viewer` may identify; None means every row.

    Only a platform superadmin is limited, to open PII windows (#111 Q12). Search and sort use this so
    that they cannot confirm a name the row itself shows masked.
    """
    if viewer is None or not is_platform_superadmin(viewer):
        return None
    spaces, people = set(), set()
    for space_id, subject_id in active_grants(viewer).values_list("makerspace_id", "subject_id"):
        if subject_id is not None:
            people.add(subject_id)
        else:
            spaces.add(space_id)
    return Q(request__makerspace_id__in=spaces) | Q(request__requester_id__in=people)
