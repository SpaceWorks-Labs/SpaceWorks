"""Archive now / unarchive / purge from the web console (#190: /control/ is a fallback).

Each calls the existing single lifecycle source (``apps.makerspaces.lifecycle``), so the
archival-money impact audit, the two-key request auto-approval, the migrated-out handoff
refusal and the purge graph are exactly the /control/ ones. Purge additionally needs the
space's slug typed back, as the /control/ purge confirmation does.
"""

from django.utils.translation import gettext
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.makerspaces.models import Makerspace

from . import serializers as s
from .errors import SpaceControlConflict
from .models import SpaceControlState
from .services_schedule import is_archived
from .views_controls import CONTROL_ERRORS, TAGS, _ControlView
from .write_policy import control_context


PURGE_REFUSED = inline_serializer("SpacePurgeRefused", {
    "detail": serializers.CharField(),
    "code": serializers.CharField(help_text="purge_refused_unsettled_money, space_not_archived or lifecycle_refused."),
    "amounts": inline_serializer("SpacePurgeUnsettledAmounts", {
        "pending_payments": serializers.DictField(child=serializers.CharField()),
        "open_event_payouts_minor": serializers.DictField(child=serializers.IntegerField()),
    }, required=False),
})


def _conflict(exc):
    """A lifecycle refusal as the typed 409. A refusal that carries its own code (``PurgeRefusedUnsettledMoney``:
    ``purge_refused_unsettled_money`` plus per-currency ``amounts``) keeps it; a plain one stays ``lifecycle_refused``."""
    code = getattr(exc, "code", None) or "lifecycle_refused"
    extra = {"amounts": exc.amounts} if hasattr(exc, "amounts") else {}
    return SpaceControlConflict(code, " ".join(exc.messages), **extra)


class ArchiveNowView(_ControlView):
    def run(self, actor, pk, data):
        from apps.makerspaces import lifecycle

        from .services_access import _clear_suspension, locked_space, locked_state

        try:
            with transaction.atomic(), control_context():
                space = locked_space(pk)
                if space.lifecycle_state == Makerspace.LifecycleState.SUSPENDED:
                    # Archiving a paused space ends the pause in the same transaction (as a
                    # scheduled archive does), so it is never both paused and archived.
                    _clear_suspension(space, locked_state(space))
                lifecycle.archive(space, actor)
        except DjangoValidationError as exc:
            raise SpaceControlConflict("space_not_active", " ".join(exc.messages)) from exc

    @extend_schema(tags=TAGS, summary="Archive a space now", request=s.SpaceControlEmptySerializer,
                   responses={200: s.HealthCardSerializer, **CONTROL_ERRORS})
    def post(self, request, makerspace_id):
        return self.control(request, makerspace_id)


class UnarchiveView(_ControlView):
    def run(self, actor, pk, data):
        from apps.makerspaces import lifecycle

        space = Makerspace.objects.get(pk=pk)
        if not is_archived(space):
            raise SpaceControlConflict("space_not_archived", gettext("This space is not archived."))
        with transaction.atomic(), control_context():
            try:
                lifecycle.unarchive(space, actor)
            except DjangoValidationError as exc:
                raise _conflict(exc) from exc
            # A purge scheduled for the archived space no longer applies.
            SpaceControlState.objects.filter(makerspace=space).update(
                purge_due_at=None, archive_on=None, scheduled_at=None, scheduled_by=None,
                schedule_note="", reminders_sent=[])

    @extend_schema(tags=TAGS, summary="Unarchive a space", request=s.SpaceControlEmptySerializer,
                   responses={200: s.HealthCardSerializer, **CONTROL_ERRORS})
    def post(self, request, makerspace_id):
        return self.control(request, makerspace_id)


class PurgeView(_ControlView):
    request_serializer = s.SpacePurgeRequestSerializer

    def run(self, actor, pk, data):
        from apps.makerspaces import lifecycle

        space = Makerspace.objects.get(pk=pk)
        if data["confirm_slug"] != space.slug:
            raise ValidationError({"confirm_slug": gettext("Type the space's slug exactly to confirm."), "code": "slug_mismatch"})
        if not is_archived(space):
            raise SpaceControlConflict("space_not_archived", gettext("Only an archived space can be purged."))
        try:
            with control_context():
                lifecycle.purge(space, actor)
        except DjangoValidationError as exc:
            raise _conflict(exc) from exc

    @extend_schema(tags=TAGS, summary="Permanently delete (purge) an archived space", request=s.SpacePurgeRequestSerializer,
                   description="409 `purge_refused_unsettled_money` carries `amounts` (`pending_payments` as decimal strings and "
                               "`open_event_payouts_minor` as integers, each keyed by lowercase currency); other refusals "
                               "are `space_not_archived` or `lifecycle_refused`.",
                   responses={204: OpenApiResponse(description="Purged."), **CONTROL_ERRORS,
                              409: OpenApiResponse(PURGE_REFUSED, description="Refused (typed `code`).")})
    def post(self, request, makerspace_id):
        get_object_or_404(Makerspace, pk=makerspace_id)
        body = s.SpacePurgeRequestSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        try:
            self.run(request.user, makerspace_id, body.validated_data)
        except DjangoValidationError as exc:
            raise _conflict(exc) from exc
        return Response(status=status.HTTP_204_NO_CONTENT)

