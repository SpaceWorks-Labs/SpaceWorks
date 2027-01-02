"""The one person a typed address names among people staff may already see (unit-scope-2 r3 F5).

One address can stand on an account and on several walk-ins, because staff typed it there. Which of them is meant
is never guessed: the answer names their account numbers, which the same forms accept instead of an address.
"""
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError


def person_by_email(visible, email, *, field):
    """The person among `visible` with this address, or None. Several of them: 400 on `field`.

    `visible` is the people this staff member may see (their space, their unit), never all accounts: the refusal
    lists numbers, and a match outside must answer exactly like no match.
    """
    found = list(visible.filter(email__iexact=email).order_by("is_walk_in", "pk")[:6])
    if len(found) > 1:
        numbers = ", ".join(gettext("%(number)s (added at the desk)") % {"number": row.pk} if row.is_walk_in
                            else str(row.pk) for row in found)
        raise ValidationError({field: [gettext(
            "Several people here have this address. Enter the account number instead: %(numbers)s.")
            % {"numbers": numbers}]})
    return found[0] if found else None
