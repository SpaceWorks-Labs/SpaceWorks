"""What one reader of the loans ledger may see, decided in one place for rows, search and sort."""
from django.db.models import Q

from apps.accounts.pii_access import open_windows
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
    windows = open_windows(viewer)
    if windows is None:
        return None
    spaces, people = windows
    return Q(request__makerspace_id__in=spaces) | Q(request__requester_id__in=people)
