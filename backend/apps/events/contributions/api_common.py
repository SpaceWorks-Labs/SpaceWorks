from functools import wraps

from django.http import Http404

from django.utils.translation import gettext
from drf_spectacular.utils import inline_serializer
from rest_framework import serializers
from rest_framework.exceptions import APIException, NotFound
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView
from apps.admin_api.permissions import IsActiveStaff
from apps.events import event_authority
from apps.events.models import Event
from apps.makerspaces.guards import require_feature, require_module
from apps.makerspaces.servability import is_servable
from apps.makerspaces.space_relation import hide_from_strangers
from .commands import active_member
from .errors import ProgrammeError
from apps.constants import PRIVATE_NO_STORE


class ProgrammeThrottle(UserRateThrottle):
    scope = "events_programme"
    rate = "90/min"


def canonical_member_not_found(handler):
    """Translate concealed domain errors only inside authenticated HTTP handlers."""
    @wraps(handler)
    def wrapped(self, *args, **kwargs):
        try:
            return handler(self, *args, **kwargs)
        except Http404 as exc:
            if not self.admin:
                raise NotFound() from exc
            raise
        except APIException as exc:
            if (not self.admin and exc.status_code == 404
                    and isinstance(exc.detail, dict) and exc.detail.get("code") == "not_found"):
                raise NotFound() from exc
            raise
    return wrapped


class ProgrammeView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ProgrammeThrottle]
    admin = False
    permission = "mentor_queue"
    feature = "events.mentoring"

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        for name in cls.http_method_names:
            if name in cls.__dict__:
                setattr(cls, name, canonical_member_not_found(cls.__dict__[name]))

    def member_event(self, request, pk, makerspace_id=None):
        active_member(request.user)
        event = Event.objects.select_related("makerspace").filter(pk=pk).first()
        if event is None:
            raise NotFound()
        if makerspace_id is not None and event.makerspace_id != makerspace_id:
            # Collaborative-origin resolution is G's adapter, never a client hint.
            raise NotFound()
        if not is_servable(event.makerspace):  # an archived space is gone for whoever has nothing there
            hide_from_strangers(request.user, event.makerspace_id)
        return event

    def gate(self, request, pk, makerspace_id=None):
        """Member-side entry gate for commands that read a body, run BEFORE it is parsed: no standing on the event is
        the 404 an absent id gets (decision 1204). Reads keep their own audience rules (public postings, drop-ins)."""
        event = self.member_event(request, pk, makerspace_id)
        from apps.events.member_standing import has_event_standing
        if not has_event_standing(request.user, event):
            raise NotFound()
        return event

    def event(self, request, pk, makerspace_id=None, *, standing=None):
        if self.admin:
            event = event_authority.get_event(request.user, pk, self.permission)
        else:
            event = self.member_event(request, pk, makerspace_id)
            if standing is not None:
                standing(event)
            require_module(event.makerspace, "events")
        if self.feature:
            require_feature(event.makerspace, self.feature)
            from .ports import ports
            ports().require_event_feature(event_id=event.pk, feature=self.feature)
        return event

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = PRIVATE_NO_STORE
        return response

    def input(self, request, serializer):
        parsed = serializer(data=request.data)
        if not parsed.is_valid():
            raise ProgrammeError("invalid_input", gettext("Check the highlighted fields."), status=400, fields=parsed.errors)
        data = parsed.validated_data
        if str(request.headers.get("Idempotency-Key", "")) != str(data["operation_id"]):
            raise ProgrammeError("idempotency_key_required", gettext("Idempotency-Key must equal operation_id."), status=400)
        return data


class AdminView(ProgrammeView):
    admin = True
    permission_classes = [IsActiveStaff]


def paginated(request, rows, project):
    pager = PageNumberPagination()
    pager.page_size = 24
    page = pager.paginate_queryset(rows, request)
    return pager.get_paginated_response([project(row) for row in page])


def page_schema(name, item):
    return inline_serializer(name=name, fields={"count": serializers.IntegerField(),
        "next": serializers.URLField(allow_null=True), "previous": serializers.URLField(allow_null=True),
        "results": item(many=True)})


def envelope(row, allowed=()):
    data = {"id": row.pk, "event_id": row.event_id, "version": row.version, "allowed_actions": list(allowed)}
    if hasattr(row, "state"):
        data["state"] = row.state
    return data
