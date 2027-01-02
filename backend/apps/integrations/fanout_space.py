"""Which space a queued notification call belongs to, read from its arguments."""

from django.db import models


_HOPS = ("event", "order", "request", "registration", "team", "project", "assignment", "obligation", "programme",
         "series", "booking", "membership", "invitation", "campaign", "payout", "claim", "award")


def _space_of(value, depth=2):
    from apps.makerspaces.models import Makerspace
    if isinstance(value, Makerspace):
        return value
    if not isinstance(value, models.Model):
        return None
    space = getattr(value, "makerspace", None)
    if isinstance(space, Makerspace):
        return space
    space_id = getattr(value, "makerspace_id", None)
    if isinstance(space_id, int):
        return Makerspace.objects.filter(pk=space_id).first()
    if depth:
        for hop in _HOPS:
            related = getattr(value, hop, None)
            found = _space_of(related, depth - 1) if isinstance(related, models.Model) else None
            if found is not None:
                return found
    return None


def _makerspace_of(args, kwargs):
    for value in (*args, *kwargs.values()):
        found = _space_of(value)
        if found is not None:
            return found
    return None
