"""Search the people a staff picker offers: one rule for events and bookings (decision 2143)."""

import re

from django.db.models import Exists, OuterRef, Q
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from apps.makerspaces.models import MakerspaceMembership

# Decision 2143: the desk searches instead of scrolling one unbounded list.
MIN_SEARCH_LENGTH = 2
_NUMBER = re.compile(r"(\d{1,9})\s*$")


def search_term(params):
    """The trimmed `q`, or '' when absent. A one-letter term is refused rather than run."""
    term = (params.get('q') or '').strip()
    if term and len(term) < MIN_SEARCH_LENGTH:
        raise ValidationError({'q': [gettext('Type at least %(count)d characters to search.')
                                     % {'count': MIN_SEARCH_LENGTH}]})
    return term


def person_search_q(term, prefix, makerspace_id):
    """Name, e-mail or this space's member number. Matching never adds a field to the row."""
    query = Q()
    for field in ('display_name', 'first_name', 'last_name', 'username', 'email'):
        query |= Q(**{f'{prefix}{field}__icontains': term})
    number = _NUMBER.search(term)
    if number:
        numbered = MakerspaceMembership.objects.filter(
            user_id=OuterRef(f'{prefix}pk'), makerspace_id=makerspace_id, member_number=int(number.group(1)),
        )
        query |= Q(Exists(numbered))
    return query
