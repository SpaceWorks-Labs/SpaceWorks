"""Which spaces and API clients the signed-in person may manage (used by `api_client_views`)."""
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import PermissionDenied

from apps.accounts import rbac
from apps.apiclients.models import ApiClient
from apps.makerspaces.models import Makerspace
from apps.makerspaces.servability import servable_queryset


def _visible_makerspace(actor, makerspace_id):
    makerspace = get_object_or_404(
        rbac.scope_by_visibility_or_action(
            actor,
            rbac.Action.MANAGE_MAKERSPACE,
            servable_queryset(),
            field="id",
        ),
        pk=makerspace_id,
    )
    if not rbac.can(actor, rbac.Action.MANAGE_MAKERSPACE, makerspace.pk):
        raise PermissionDenied()
    return makerspace


def _visible_clients(actor):
    return rbac.scope_by_visibility_or_action(
        actor, rbac.Action.MANAGE_MAKERSPACE, ApiClient.objects.all()
    )


def _related_makerspace(makerspace_id):
    if makerspace_id is None:
        return None
    return Makerspace.objects.get(pk=makerspace_id)
