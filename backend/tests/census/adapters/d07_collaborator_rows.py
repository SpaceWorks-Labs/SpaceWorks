"""Collaborator fixtures that need a SECOND tenant (D07 round 5), built through the real invite services.

An event's host makerspace can never be its own collaborator (EventCollaborator.clean and both invite services),
so the collaboration row's `makerspace` must be another servable space. That second tenant is the one the object
census already seeds when present (`d07-object-away`), otherwise a fresh live space from the shared helper. The
rows come from `invite_collaborators` (event) and `services_series_collaboration.invite_collaborators` (series),
never from `model.save()`: the audit entry, the host/collaborator lock order and the module re-check are the
writers' own. Callers hold the home tenant's boundary gate (local_row), like every other constructed row.
"""
LABELS = frozenset({"events.EventCollaborator", "events.EventSeriesCollaborator"})
AWAY_SLUGS = ("d07-object-away", "d07-collab-away")


def away_space(world):
    from apps.makerspaces.models import Makerspace
    if "d07_collab_away" in world.objects:
        return world.objects["d07_collab_away"]
    away = Makerspace.objects.filter(slug__in=AWAY_SLUGS).exclude(pk=world.space.pk).order_by("slug").first()
    if away is None:
        from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
        away = live_space("d07-collab-away", MODULE_KEYS)
    world.objects["d07_collab_away"] = away
    return away


def collaborator_row(model, world):
    label = model._meta.label
    if label not in LABELS:
        return None
    from tests.census.adapters.d07_models import local_row
    away = away_space(world)
    if label == "events.EventCollaborator":
        from apps.events.collaborator_services import invite_collaborators
        from apps.events.models import Event
        event = local_row(Event, world)
        invite_collaborators(event, actor=world.actor, slugs=[away.slug])
        return model.objects.get(event=event, makerspace=away)
    from apps.events.models import EventSeries
    from apps.events.services_series_collaboration import invite_collaborators
    series = local_row(EventSeries, world)
    invite_collaborators(series, actor=world.actor, slugs=[away.slug])
    return model.objects.get(series=series, makerspace=away)
