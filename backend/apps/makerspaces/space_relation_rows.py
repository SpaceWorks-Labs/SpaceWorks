"""The stranger rule of ``space_relation`` for routes with a tie or an offer of their own.

Some rows (a report, a gift, a place on a waiting list) are known to one route only: whoever has one is no stranger
there. And a space may lend, sell or take gifts in public: then anybody may ask, for the space is no secret.
"""
from apps.makerspaces.models import Makerspace
from apps.makerspaces.servability import servable_queryset
from apps.makerspaces.space_relation import hide_from_strangers


def hide_unless_own(user, makerspace_id, *own_rows):
    """404 for a person with nothing in the space and none of these rows (querysets, already narrowed to both)."""
    if not any(rows.exists() for rows in own_rows):
        hide_from_strangers(user, makerspace_id)


def hide_unless_offered(user, makerspace_id, offered, *own_rows):
    """The same, except where a live space offers this to everybody: ``offered(space)`` answers that."""
    space = servable_queryset(Makerspace.objects.filter(pk=makerspace_id)).first()
    if space is None or not offered(space):
        hide_unless_own(user, makerspace_id, *own_rows)
