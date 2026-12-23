"""Unit-limited staff see only their unit's people on every event surface (decisions 963, 2196).

Staff with no unit scope (and superadmins) are untouched. A person with no membership belongs to no
unit, so a scoped actor never sees them (fail closed). The live door check-in deliberately does not
use this: it admits whoever stands there.
"""
from django.utils.translation import gettext
from rest_framework.exceptions import NotFound

from apps.events.models_registration import EventRegistration
from apps.makerspaces.member_unit_scope import allowed_user_ids, narrow_user_queryset, require_user_in_scope

ACTION = "manage_events"


def narrow(queryset, actor, makerspace_id, user_lookup):
    return narrow_user_queryset(queryset, actor, makerspace_id, user_lookup, ACTION)


def allowed_ids(actor, makerspace_id):
    """None = everyone; otherwise the user ids this actor may be shown."""
    return allowed_user_ids(actor, makerspace_id, ACTION)


def require(actor, makerspace_id, user_id):
    """The same 404 as a missing row when `user_id` is outside the actor's unit."""
    require_user_in_scope(actor, makerspace_id, user_id, ACTION)


def require_registrations(actor, event, registration_ids):
    """Refuse a chosen set holding anyone outside the actor's unit, as if the row did not exist."""
    allowed = allowed_ids(actor, event.makerspace_id)
    if allowed is None:
        return
    chosen = EventRegistration.objects.filter(event=event, pk__in=registration_ids)
    if chosen.exclude(member_id__in=allowed).exists() or chosen.filter(member__isnull=True).exists():
        raise NotFound(gettext("A selected registration was not found for this event."))
