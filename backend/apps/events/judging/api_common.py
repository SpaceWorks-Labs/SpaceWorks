"""No-store APIs, exact origin/member target checks and schema helpers."""

from django.utils.translation import gettext
from collections.abc import Mapping
from uuid import UUID

from django.http import Http404
from drf_spectacular.utils import OpenApiParameter, extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts.tenant_refusal import has_staff_standing
from apps.admin_api.permissions import IsActiveStaff
from apps.apiclients.throttling import ClientTierRateThrottle
from apps.events import event_authority
from apps.events.models import Event
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.makerspaces.guards import require_feature, require_module
from apps.payments.payout_session import full_session, require_full_session
from .boundary import active_member
from .feature import PEOPLES_CHOICE, PRIZE_PAYOUTS
from .ports import runtime
from .errors import ProgrammeError

ERRORS = {status: ErrorSerializer for status in (400, 401, 403, 404, 409, 410, 413, 423, 429, 503)}
PAGE = [OpenApiParameter("page", int, OpenApiParameter.QUERY)]


def schema(*, request=None, response=None, status=200, page=False, public=False, description="", summary=None):
    if page and isinstance(response, serializers.ListSerializer):
        child = response.child
        response = inline_serializer(name=f"{type(child).__name__}Page", fields={
            "count": serializers.IntegerField(), "next": serializers.URLField(allow_null=True),
            "previous": serializers.URLField(allow_null=True), "results": type(child)(many=True),
        })
    parameters = list(PAGE) if page else []
    if request is not None:
        parameters.append(OpenApiParameter("Idempotency-Key", str, OpenApiParameter.HEADER, required=True,
                                           description="The command operation_id UUID; replay requires identical body and route."))
    return extend_schema(tags=["Event programme judging"], request=request,
        responses={status: response, **ERRORS}, parameters=parameters,
        **({"auth": []} if public else {}), description=description, summary=summary)


def paginated(request, rows, serializer=None, **extra):
    paginator = PageNumberPagination()
    paginator.page_size = 24
    page = paginator.paginate_queryset(rows, request)
    result = serializer(page, many=True).data if serializer else page
    response = paginator.get_paginated_response(result)
    response.data.update(extra)
    return response


SKIP = object()   # no pre-authorization: the view authorizes elsewhere (member routes, reads, other modules)
MONEY = object()  # record_payment or the Event Manager, as `prize_access.event_for_money`
CLAIM_REVEAL = "events-programme-admin-prize-claim-reveal"
PRIZE_COMMAND_FEATURES = {
    "events-programme-admin-prize-payouts": (),
    "events-programme-admin-prize-payouts-reverse": (),
    "events-programme-admin-prize-split": ("events.prize_claims",),
    "events-programme-admin-peoples-choice-payouts": ("events.project_gallery", PEOPLES_CHOICE),
    CLAIM_REVEAL: ("events.prize_claims",),
}


def _gate_prize_command(request, event_id, route):
    """Apply the switch before a local refusal and before the reveal session checks."""
    from .payouts import may_record

    event = Event.objects.select_related("makerspace").filter(pk=event_id).first()
    actor = request.user
    if event is None or not has_staff_standing(actor, event.makerspace_id):
        return
    if route != CLAIM_REVEAL and may_record(actor, event.makerspace_id):
        return
    space = require_module(event.makerspace, "events")
    for feature in ("events.hackathons", PRIZE_PAYOUTS, *PRIZE_COMMAND_FEATURES[route]):
        require_feature(space, feature)


class PrivateView(APIView):
    permission_classes = [IsActiveStaff]
    throttle_classes = [ClientTierRateThrottle]
    throttle_scope = "public_read"
    #: Decision 1169: authorize before reading the command. A staff write view names the event permission its workflow
    #: demands (`None` = Event Manager only, `MONEY` = money recorder); a caller without it is refused 403 (staff
    #: standing) or 404 (none) before the Idempotency-Key and the body are validated. Opt-in: the default is SKIP.
    command_permission = SKIP

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if request.method in ("POST", "PATCH", "PUT", "DELETE"):
            self.authorize_command(request, kwargs)
            self.validate_command_header(request)
            if request.method == "POST" and getattr(request.resolver_match, "url_name", None) == CLAIM_REVEAL:
                if full_session(request):  # 224c/517: a native or token caller is refused by the session check first
                    _gate_prize_command(request, kwargs["pk"], CLAIM_REVEAL)

    def authorize_command(self, request, kwargs):
        permission = self.command_permission
        if permission is SKIP or "pk" not in kwargs:
            return
        if permission is MONEY:
            from .prize_access import event_for_money
            route = getattr(request.resolver_match, "url_name", None)
            if request.method == "POST" and route in PRIZE_COMMAND_FEATURES:
                _gate_prize_command(request, kwargs["pk"], route)
            event_for_money(request.user, kwargs["pk"])
        else:
            event_authority.get_event(request.user, kwargs["pk"], permission)

    @staticmethod
    def validate_command_header(request):
        try:
            if not isinstance(request.data, Mapping):
                raise ValueError
            operation = UUID(str(request.data.get("operation_id")))
            header = UUID(str(request.headers.get("Idempotency-Key")))
            if operation != header:
                raise ValueError
        except (ValueError, TypeError, AttributeError) as exc:
            raise ProgrammeError("invalid_idempotency_key", gettext("Idempotency-Key must match the command operation_id."), status=400) from exc

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "no-store, private"
        response["X-Content-Type-Options"] = "nosniff"
        return response


class StaffPayoutView(PrivateView):
    """Staff commands about prize money: the same session as the lists they belong to, asked before anything else (224c)."""
    command_permission = MONEY

    def authorize_command(self, request, kwargs):
        require_full_session(request)
        super().authorize_command(request, kwargs)


class MemberView(PrivateView):
    permission_classes = [IsAuthenticated]

    #: False for a command any active account may issue (the People's choice vote, decision 486 / #181 S3).
    standing_gate = True

    def authorize_command(self, request, kwargs):
        """A caller with no standing on this event gets a bare 404 before the header and body (decision 1204)."""
        if self.standing_gate and "pk" in kwargs and "makerspace_id" in kwargs:
            from apps.events.member_standing import require_event_standing
            event = Event.objects.select_related("makerspace").filter(
                pk=kwargs["pk"], makerspace_id=kwargs["makerspace_id"]).first()
            if event is None:
                raise Http404
            require_event_standing(request.user, event)

    def event(self, request, pk, makerspace_id):
        active_member(request.user)
        event = Event.objects.select_related("makerspace").filter(pk=pk, makerspace_id=makerspace_id).first()
        if event is None:
            raise Http404
        runtime().require_programme(event)
        return event


def admin_event(request, pk, permission="manage_hackathon"):
    event = event_authority.get_event(request.user, pk, permission)
    runtime().require_programme(event)
    return event


def admin_event_for(actor, pk, permission="manage_hackathon"):
    """`admin_event` for a service that holds the actor, not the request."""
    event = event_authority.get_event(actor, pk, permission)
    runtime().require_programme(event)
    return event
