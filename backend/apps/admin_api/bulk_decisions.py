"""Decision 242 / U5: bulk approve, reject and refund-decision endpoints for the high-volume queues.

Each handler runs the SAME single-row service as the single-item route, with the SAME per-row authority lookup
(`rbac.scope_by_action`, the booking and event authority, the refund-case reach), inside ONE transaction: the
batch is all-or-nothing, so a refusal on any row rolls every earlier row back and names the failing id. The
services emit their own audit entry per row, so the trail is one row per decision, never one blob. At most 50
ids per call; ids must be unique.
"""

from contextlib import ExitStack, contextmanager, nullcontext

from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction
from django.http import Http404
from drf_spectacular.utils import OpenApiResponse, extend_schema, extend_schema_serializer
from rest_framework import serializers
from rest_framework.exceptions import APIException, NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.admin_api.permissions import IsActiveStaff
from apps.hardware_requests.exceptions import WORKFLOW_ERRORS, ErrorSerializer
from django.utils.translation import gettext


@extend_schema_serializer(component_name="BulkFailure")
class BulkFailureSerializer(ErrorSerializer):
    failed_id = serializers.IntegerField()
    cause = serializers.JSONField()


MAX_IDS = 50
ERRORS = {code: OpenApiResponse(ErrorSerializer) for code in (400, 401, 403, 404, 409)}
ERRORS[409] = OpenApiResponse(BulkFailureSerializer)


class BulkFailed(APIException):
    status_code = 409
    default_code = "bulk_failed"

    def __init__(self, failed_id, cause):
        detail = getattr(cause, "detail", None)
        if not isinstance(detail, (dict, list, str)):
            detail = "not_found" if cause == "not_found" else gettext(str(cause))
        self.detail = {"detail": gettext("Nothing was changed: one item could not be decided."), "code": "bulk_failed",
                       "failed_id": failed_id, "cause": detail}


class BulkIds(serializers.Serializer):
    ids = serializers.ListField(child=serializers.IntegerField(min_value=1), allow_empty=False, max_length=MAX_IDS)
    reason = serializers.CharField(required=False, allow_blank=True, max_length=500, default="")

    def validate_ids(self, value):
        if len(value) != len(set(value)):
            raise serializers.ValidationError(gettext("Ids must be unique."))
        return value


class BulkResultSerializer(serializers.Serializer):
    decided = serializers.IntegerField()
    ids = serializers.ListField(child=serializers.IntegerField())


class RefundBulkIds(BulkIds):
    keep_membership = serializers.BooleanField(required=False)


@contextmanager
def _bulk_row(pk):
    """Use the same row-attributed refusal during preparation and decision."""
    try:
        yield
    except (Http404, ObjectDoesNotExist) as exc:
        raise BulkFailed(pk, "not_found") from exc
    except (APIException, *WORKFLOW_ERRORS) as exc:
        # Structured module/capability refusals keep their original typed cause.
        cause = "not_found" if isinstance(exc, NotFound) and exc.get_codes() == "not_found" else exc
        raise BulkFailed(pk, cause) from exc


class _BulkView(APIView):
    permission_classes = [IsActiveStaff]
    decisions = ()
    needs_reason = ()

    def decide(self, actor, pk, decision, reason):  # pragma: no cover - overridden
        raise NotImplementedError

    def prepare(self, actor, ids):
        return nullcontext()

    def post(self, request, decision):
        payload = BulkIds(data=request.data)
        payload.is_valid(raise_exception=True)
        ids, reason = payload.validated_data["ids"], payload.validated_data["reason"]
        if decision in self.needs_reason and not reason.strip():
            raise serializers.ValidationError({"reason": gettext("A reason is required for this decision.")})
        with self.prepare(request.user, ids), transaction.atomic():
            for pk in ids:
                with _bulk_row(pk), transaction.atomic():
                    self.decide(request.user, pk, decision, reason)
        return Response({"decided": len(ids), "ids": ids})


class RequestBulkDecideView(_BulkView):
    needs_reason = ("reject",)

    @extend_schema(tags=["Admin requests"], summary="Accept or reject many borrow requests (all or nothing)",
                   description="`decision` in the path: accept | reject (reject needs `reason`). Per-row authority as "
                               "the single routes; one audit row each; up to 50 ids.",
                   request=BulkIds, responses={200: BulkResultSerializer, **ERRORS})
    def post(self, request, decision):
        self._require_request_authority(request)  # authorize before validating the word and body (1169)
        if decision not in ("accept", "reject"):
            raise serializers.ValidationError({"decision": gettext("Use accept or reject.")})
        BulkIds(data=request.data).is_valid(raise_exception=True)
        return super().post(request, decision)

    def _require_request_authority(self, request):
        """Request-level gate before any row runs (782/790): depends only on the actor, never on the rows' spaces."""
        from apps.accounts import rbac
        from apps.admin_api.bulk_decision_gates import require_request_batch_authority

        decision = self.kwargs["decision"]
        require_request_batch_authority(
            request.user, rbac.Action.ACCEPT_REQUEST if decision == "accept" else rbac.Action.REJECT_REQUEST)

    def decide(self, actor, pk, decision, reason):
        from apps.accounts import rbac
        from apps.hardware_requests import workflow
        from apps.hardware_requests.review_views import _scoped_request

        if decision == "accept":
            workflow.accept_request(actor, _scoped_request(actor, pk, rbac.Action.ACCEPT_REQUEST), accepted=None)
        else:
            workflow.reject_request(actor, _scoped_request(actor, pk, rbac.Action.REJECT_REQUEST), reason)


class BookingBulkDecideView(_BulkView):
    needs_reason = ("reject",)

    @extend_schema(tags=["Admin bookings"], summary="Approve or reject many bookings (all or nothing)",
                   description="`decision` in the path: approve | reject (reject needs `reason`). Request-level gate (787/790, actor-only): a caller holding neither manage_bookings nor any booking grant gets 403 (staff) or 404; rows without a grant stay per-item failures.",
                   request=BulkIds, responses={200: BulkResultSerializer, **ERRORS})
    def post(self, request, decision):
        self._gate(request)  # authorize before validating the word and body (1169)
        if decision not in ("approve", "reject"):
            raise serializers.ValidationError({"decision": gettext("Use approve or reject.")})
        BulkIds(data=request.data).is_valid(raise_exception=True)
        return super().post(request, decision)

    def _gate(self, request):
        from apps.admin_api.bulk_decision_gates import require_booking_batch_authority
        require_booking_batch_authority(request.user)  # 787/790

    def decide(self, actor, pk, decision, reason):
        from apps.bookings import services
        from apps.bookings.views_admin_booking_actions import _manageable_booking

        booking = _manageable_booking(actor, pk)
        if decision == "approve":
            services.approve_booking(booking, actor=actor)
        else:
            services.reject_booking(booking, actor=actor, reason=reason)


class RegistrationBulkDecideView(_BulkView):
    @contextmanager
    def prepare(self, actor, ids):
        from apps.events.event_permissions import MANAGE_REGISTRATIONS
        from apps.events.programme_locks import event_scopes
        from apps.events.services_write_boundary import write_boundary
        from apps.events.views_admin_event_detail import _manageable_registration

        events, event_rows, tenant_rows, account_rows = {}, {}, {}, {}
        for pk in ids:
            with _bulk_row(pk):
                # Scope and gate EVERY row before preparation can provision keys.
                registration = _manageable_registration(actor, pk, MANAGE_REGISTRATIONS)
                events.setdefault(registration.event_id, registration.event)
                event_rows.setdefault(registration.event_id, pk)
                tenants, accounts = event_scopes(event_id=registration.event_id)
                for tenant_id in tenants:
                    tenant_rows.setdefault(tenant_id, pk)
                for account_id in (*accounts, actor.pk):
                    account_rows.setdefault(account_id, pk)
        # Prepare once, then lock the entire declared batch before deciding a row.
        # The boundary remains active through the outer transaction's completion.
        def revalidate(fresh):
            from apps.events.services_preflight import fresh_actor
            live = fresh_actor(actor)
            for pk in ids:
                with _bulk_row(pk):
                    _manageable_registration(live, pk, MANAGE_REGISTRATIONS)

        with ExitStack() as stack:
            try:
                stack.enter_context(write_boundary(next(iter(events.values())), actor=actor,
                    additional_event_ids=tuple(events), allow_cross_tenant=True, revalidate=revalidate))
            except BulkFailed:
                raise
            except (Http404, ObjectDoesNotExist, APIException, *WORKFLOW_ERRORS) as exc:
                # Shared failures use the first affected input, never an unrelated
                # healthy registration. The internal scope is not response data.
                affected_event = event_rows.get(getattr(exc, "preparation_event_id", None), ids[0])
                affected_account = account_rows.get(getattr(exc, "fence_account_id", None), affected_event)
                tenant_id = getattr(exc, "fence_tenant_id", None) or getattr(exc, "preparation_tenant_id", None)
                failed_id = tenant_rows.get(tenant_id, affected_account)
                with _bulk_row(failed_id):
                    raise
            yield

    @extend_schema(tags=["Admin events"], summary="Approve or reject many event registrations (all or nothing)",
                   description="`decision` in the path: approve | reject. Authority is each event's manage_registrations. Request-level gate (787/790, actor-only): a caller holding neither manage_events nor any event grant gets 403 (staff) or 404; rows without a grant stay per-item failures.",
                   request=BulkIds, responses={200: BulkResultSerializer, **ERRORS})
    def post(self, request, decision):
        self._gate(request)  # authorize before validating the word and body (1169)
        if decision not in ("approve", "reject"):
            raise serializers.ValidationError({"decision": gettext("Use approve or reject.")})
        BulkIds(data=request.data).is_valid(raise_exception=True)
        return super().post(request, decision)

    def _gate(self, request):
        from apps.admin_api.bulk_decision_gates import require_registration_batch_authority
        BulkIds(data=request.data).is_valid(raise_exception=True)
        require_registration_batch_authority(request.user)  # 787/790

    def decide(self, actor, pk, decision, reason):
        from apps.events import services_registration_state as state
        from apps.events.event_permissions import MANAGE_REGISTRATIONS
        from apps.events.views_admin_event_detail import _manageable_registration

        registration = _manageable_registration(actor, pk, MANAGE_REGISTRATIONS)
        (state.approve_registration if decision == "approve" else state.reject_registration)(registration, actor=actor)


class RefundCaseBulkDecideView(_BulkView):
    needs_reason = ("decline",)

    @extend_schema(tags=["Payments"], summary="Approve or decline many refund cases (all or nothing)",
                   description=("`decision` in the path: approve | decline (decline needs `reason`, the note shown to "
                                "the member). Approve takes each case's due amount and requires `keep_membership` "
                                "for membership cases (400 `keep_membership_required`). Offline-paid cases need "
                                "individual receipts and fail the batch."),
                   request=RefundBulkIds, responses={200: BulkResultSerializer, **ERRORS})
    def post(self, request, makerspace_id, decision):
        if decision not in ("approve", "decline"):
            raise serializers.ValidationError({"decision": gettext("Use approve or decline.")})
        self.makerspace_id = makerspace_id
        from apps.payments.refund_case_access import require_queue
        require_queue(request.user, makerspace_id)  # 782: request-level 404/403 ahead of any per-row 409
        payload = RefundBulkIds(data=request.data)
        payload.is_valid(raise_exception=True)
        # DRF's HTML BooleanField treats an omitted checkbox as false. This choice must be sent explicitly.
        self.keep_membership = payload.validated_data.get("keep_membership") if "keep_membership" in request.data else None
        try:
            return super().post(request, decision)
        except BulkFailed as exc:
            cause = exc.detail["cause"]
            if isinstance(cause, dict) and cause.get("code") == "keep_membership_required":
                raise exc.__cause__ from None
            raise

    def decide(self, actor, pk, decision, reason):
        from apps.payments.refund_case_access import get_visible_case, require_queue
        from apps.payments.services_refund_decisions import approve_case, decline_case

        require_queue(actor, self.makerspace_id)
        case = get_visible_case(actor, self.makerspace_id, pk)
        if decision == "approve":
            approve_case(case, actor=actor, keep_membership=self.keep_membership)
        else:
            decline_case(case, actor=actor, note=reason)
