"""Staff list, detail, and intake views for machine-service requests."""

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.views import APIView

from apps.accounts.staff_identity import person_q
from apps.accounts import rbac
from apps.accounts.models import User
from apps.admin_api.list_options import PAGE_PARAMETER, page_schema, paginated_response
from apps.admin_api.machine_service_list_filters import (
    JOB_COUNTS_FIELD,
    JOB_LIST_FILTERS,
    SEARCH_INCOMPLETE_FIELD,
    job_counts,
    narrow_jobs,
    search_incomplete,
    wants_counts,
)
from apps.admin_api.permissions import IsActiveStaff
from apps.admin_api.serializers_machine_service import (
    MachineServiceRequestSerializer,
    MachineServiceSubmitSerializer,
)
from apps.admin_api.views_machine_service_common import (
    SERVICE_ERRORS,
    SERVICE_FILTERS,
    _read_or_collect_queryset,
    _readable_or_collectable_request,
    _response,
    _visible_makerspace,
)
from apps.machines import role_scope, service_workflow
from apps.machines.models import Machine
from apps.makerspaces.member_unit_scope import narrow_memberships
from apps.makerspaces.models import MakerspaceMembership
from apps.payments.models import Payment


class MachineServiceRequestListCreateView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Admin machine service"],
        summary="List machine service requests",
        operation_id="api_v1_admin_makerspaces_machine_service_requests_list",  # keeps the published name (2157)
        description="Newest first, paginated like every staff list: `{count, next, previous, results}`, 24 per page. "
        "Every filter narrows the scoped set before paging; `counts=true` adds the status-tab and unpaid counts.",
        parameters=[*SERVICE_FILTERS, *JOB_LIST_FILTERS, PAGE_PARAMETER],
        responses={200: page_schema("MachineServiceRequestPage", MachineServiceRequestSerializer,
                                    counts=JOB_COUNTS_FIELD, search_incomplete=SEARCH_INCOMPLETE_FIELD),
                   **SERVICE_ERRORS},
    )
    def get(self, request, makerspace_id, *args, **kwargs):
        makerspace = _visible_makerspace(
            request.user, makerspace_id, rbac.Action.COLLECT_SERVICE_REQUEST
        )
        # Decision 963: a unit/grouping-limited machine staff member reads only in-scope members' requests
        # (applied inside `_read_or_collect_queryset`, the same set the board, detail and actions use).
        scoped = _read_or_collect_queryset(request.user, makerspace.pk)
        rows = narrow_jobs(request, scoped, makerspace_id=makerspace.pk)  # paged-lists-r1 F1: filters narrow the scoped set before paging
        from apps.machines.service_queue_eta import queue_snapshot_for

        def serialize(page):
            payments = Payment.objects.filter(
                makerspace=makerspace,
                subject_type=Payment.SubjectType.MACHINE_SERVICE_REQUEST,
                subject_id__in=[row.pk for row in page],
            )
            payment_map = {payment.subject_id: payment for payment in payments}
            return MachineServiceRequestSerializer(
                page, many=True,
                context={"payments_by_subject_id": payment_map, "queue_snapshot": queue_snapshot_for(page)},
            ).data

        response = paginated_response(request, self, rows.order_by("-created_at", "-pk"), serialize)
        if wants_counts(request):
            response.data["counts"] = job_counts(request, makerspace.pk, scoped)
        response.data["search_incomplete"] = search_incomplete(request)  # paged-lists-r3 F1: on every page
        return response

    @extend_schema(
        tags=["Admin machine service"],
        summary="Submit a machine service request for a member",
        request=MachineServiceSubmitSerializer,
        responses={201: MachineServiceRequestSerializer, **SERVICE_ERRORS},
    )
    def post(self, request, makerspace_id, *args, **kwargs):
        makerspace = _visible_makerspace(request.user, makerspace_id)
        serializer = MachineServiceSubmitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        member = get_object_or_404(narrow_memberships(
            MakerspaceMembership.objects.select_related("user").filter(
                person_q("user__"),
                makerspace=makerspace,
                status="active",
                user_id=data["requester_id"],
                user__is_active=True,
                user__access_status=User.AccessStatus.ACTIVE,
            ), request.user, makerspace.pk, "manage_machines"))  # decision 963: scope
        machine = get_object_or_404(
            Machine.objects.filter(
                role_scope.scoped_q(request.user, [makerspace.pk]),
                makerspace=makerspace,
            ),
            pk=data["machine_id"],
        )
        requester = member.user
        row = service_workflow.submit(
            machine,
            requester,
            actor=request.user,
            member=requester,
            requester_name=(
                data.get("requester_name")
                or requester.get_full_name().strip()
                or requester.username
            ),
            contact_email=data.get("contact_email") or requester.email,
            contact_phone=data.get("contact_phone") or requester.phone,
            title=data["title"],
            description=data.get("description", ""),
            source_link=data.get("source_link", ""),
            capability_payload=data.get("capability_payload"),
            certification_override_reason=data.get("certification_override_reason", ""),
        )
        return _response(row, status.HTTP_201_CREATED)


class MachineServiceRequestDetailView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Admin machine service"],
        summary="Retrieve a machine service request",
        responses={200: MachineServiceRequestSerializer, **SERVICE_ERRORS},
    )
    def get(self, request, pk, *args, **kwargs):
        return _response(_readable_or_collectable_request(request.user, pk))
