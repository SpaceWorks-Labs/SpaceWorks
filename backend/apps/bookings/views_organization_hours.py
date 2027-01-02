"""Open item B13: staff routes for an organization's hours bank at one space.

`GET/PATCH .../makerspace/<id>/organizations/<org>/hours-bank/` reads and sets the allowance;
`GET/POST .../hours-bank/ledger/` lists the append-only ledger and appends a manual grant or adjustment.
An unservable space or a caller without staff standing there receives 404 `not_found`. For staff with standing,
the `bookings` module and `bookings.organization_bookings` feature are checked first and return 404
`module_disabled` or `feature_disabled` when off. An unlinked or missing organization returns 404 `not_found`.
For a linked pair, staff with neither `manage_bookings` nor `manage_members` receive 403 `permission_denied`.
Staff with either action may proceed. Organization admins read their own balance through
`views_organization_hours_org`.
"""
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.accounts.tenant_refusal import has_staff_standing
from apps.admin_api.permissions import IsActiveStaff
from apps.makerspaces.colleague_names import Colleagues
from apps.makerspaces.guards import feature_off, require_module
from apps.makerspaces.member_unit_scope import require_space_wide_any
from apps.makerspaces.models import Makerspace
from apps.makerspaces.servability import servable_queryset
from apps.organizations.models import Organization

from . import organization_hours_admin as service
from .organization_booking import FEATURE, organization_bookings_on
from .serializers_organization_hours import (
    OrganizationHoursAdjustSerializer, OrganizationHoursBankSerializer, OrganizationHoursBankWriteSerializer,
    OrganizationHoursLedgerPageSerializer, OrganizationHoursLedgerRowSerializer,
)
from .views_admin_booking_create import ERRORS
from .views_grant_pagination import PAGE_PARAMETERS
from apps.constants import PRIVATE_NO_STORE, PRIVATE_NO_STORE_HEADERS

TAG = "Admin bookings"
CONTRACT = ("An unservable space or a caller without staff standing there receives 404 not_found. For staff "
            "with standing, the bookings module and bookings.organization_bookings feature are checked first. "
            "An off switch returns 404 module_disabled or feature_disabled. An unlinked or missing organization "
            "returns 404 not_found. For a linked pair, either manage_bookings or manage_members grants access. "
            "Staff with neither action receive 403 permission_denied. These hours count in every room, so staff "
            "limited to one unit read them and receive 403 unit_scope_forbids for a change.")
#: Either one opens these hours.
ACTIONS = (rbac.Action.MANAGE_BOOKINGS, rbac.Action.MANAGE_MEMBERS)


def linked_target(makerspace_id, organization_id):
    """`(makerspace, organization)` for a linked pair, else 404; the feature must be on."""
    space = get_object_or_404(servable_queryset(Makerspace.objects.all()), pk=makerspace_id)
    require_module(space, "bookings")
    if not organization_bookings_on(space):
        raise feature_off(FEATURE)
    organization = Organization.objects.filter(
        pk=organization_id, makerspace_links__makerspace=space).first()
    if organization is None:
        raise NotFound()
    return space, organization


def staff_target(request, makerspace_id, organization_id):
    if not has_staff_standing(request.user, makerspace_id):
        raise NotFound()
    target = linked_target(makerspace_id, organization_id)
    allowed = rbac.makerspaces_for_actions(request.user, *ACTIONS)
    if allowed is not rbac.ALL and makerspace_id not in allowed:
        raise PermissionDenied()
    return target


def change_target(request, makerspace_id, organization_id):
    space, organization = staff_target(request, makerspace_id, organization_id)
    require_space_wide_any(request.user, space.pk, ACTIONS)  # an organization belongs to no unit (decision 2252)
    return space, organization


def ledger_page(request, rows, *, staff, knows=None):
    paginator = PageNumberPagination()
    paginator.page_size = 24
    page = paginator.paginate_queryset(rows, request)
    response = paginator.get_paginated_response(
        OrganizationHoursLedgerRowSerializer(page, many=True, context={"staff": staff, "knows": knows}).data)
    response["Cache-Control"] = PRIVATE_NO_STORE
    return response


class OrganizationHoursBankView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="An organization's hours bank at this space", description=CONTRACT,
                   responses={200: OrganizationHoursBankSerializer, **ERRORS})
    def get(self, request, makerspace_id, organization_id):
        space, organization = staff_target(request, makerspace_id, organization_id)
        return Response(OrganizationHoursBankSerializer(service.state(space, organization)).data,
                        headers=PRIVATE_NO_STORE_HEADERS)

    @extend_schema(tags=[TAG], summary="Set an organization's hours allowance", description=CONTRACT,
                   request=OrganizationHoursBankWriteSerializer,
                   responses={200: OrganizationHoursBankSerializer, **ERRORS})
    def patch(self, request, makerspace_id, organization_id):
        space, organization = change_target(request, makerspace_id, organization_id)
        body = OrganizationHoursBankWriteSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        service.update_allowance(space, organization, request.user, **body.validated_data)
        return Response(OrganizationHoursBankSerializer(service.state(space, organization)).data)


class OrganizationHoursLedgerView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="An organization's hours ledger (newest first)", description=CONTRACT,
                   parameters=PAGE_PARAMETERS, responses={200: OrganizationHoursLedgerPageSerializer, **ERRORS})
    def get(self, request, makerspace_id, organization_id):
        space, organization = staff_target(request, makerspace_id, organization_id)
        return ledger_page(request, service.ledger_rows(space, organization), staff=True,
                           knows=Colleagues(request.user, space.pk, ACTIONS).knows_staff)

    @extend_schema(tags=[TAG], summary="Grant or adjust an organization's hours",
                   description=CONTRACT + " A reason is required; the balance may not go below zero.",
                   request=OrganizationHoursAdjustSerializer,
                   responses={201: OrganizationHoursLedgerRowSerializer, **ERRORS})
    def post(self, request, makerspace_id, organization_id):
        space, organization = change_target(request, makerspace_id, organization_id)
        body = OrganizationHoursAdjustSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        row = service.adjust(space, organization, request.user, **body.validated_data)
        return Response(OrganizationHoursLedgerRowSerializer(row, context={"staff": True}).data, status=201)
