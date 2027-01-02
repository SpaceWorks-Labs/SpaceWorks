"""DEEP-UX-5: the staff Requests hub -- every request, application and approval waiting on a staff member."""

from .sources_events import SOURCES as _EVENTS
from .sources_lending import SOURCES as _LENDING
from .sources_money import SOURCES as _MONEY
from .sources_card_photo import SOURCES as _CARD_PHOTO
from .sources_people import SOURCES as _PEOPLE
from .sources_community import SOURCES as _COMMUNITY
from .sources_programme import SOURCES as _PROGRAMME
from .sources_work import SOURCES as _WORK
from .sources_safety_ops import SOURCES as _SAFETY_OPS

# Display order of the type filter: the counter's queues first, then people, events, operations, money.
SOURCES = (*_LENDING, *_PEOPLE, *_COMMUNITY, *_CARD_PHOTO, *_EVENTS, *_PROGRAMME, *_WORK, *_SAFETY_OPS, *_MONEY)


def available_sources(actor, space):
    """The types this actor may see in this space (each source checks its own switch and action)."""
    return [source for source in SOURCES if source.available(actor, space)]


def sources_for(request, space):
    """The same for one request: a type that only another session reads is neither listed nor counted."""
    return [source for source in available_sources(request.user, space)
            if source.session is None or source.session(request)]


__all__ = ["SOURCES", "available_sources", "sources_for"]
