"""Staff routes for programmes: list/create per organisation, read/change/delete one,
its design, its approval switch. Authority by action on the host space (`access`)."""
from django.db.models import Count, Q
from django.utils.translation import gettext
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.admin_api.request_parsing import require_object
from apps.openapi_errors import errors
from apps.makerspaces.member_unit_scope import require_space_wide
from apps.card_designs.serializers import CardDesignSerializer
from apps.card_designs.serializers_openapi import ApprovalLevelRequestSerializer, ApprovalLevelSerializer

from . import services
from .access import MANAGE, VIEW, programme_for, programmes_for, whole_space_rows
from .serializers import CARD_STATUSES, IdProgrammeCreateSerializer, IdProgrammeSerializer
from .serializers_openapi import ProgrammePatchRequestSerializer, ProgrammeStaleVersionSerializer

TAGS = ["ID programmes"]


class OrganizationProgrammeListView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, summary="Programmes this organisation runs (that you can see)", request=None,
                   description="Archived programmes are left out unless `archived=true`, which lists only them.",
                   parameters=[OpenApiParameter("archived", bool, required=False)],
                   responses={200: IdProgrammeSerializer(many=True), **errors(401, 403)})
    def get(self, request, organization_id):
        from apps.accounts import rbac
        from apps.card_designs.switches import programmes_on
        if not rbac.makerspaces_for_action(request.user, VIEW):  # 593(2): no VIEW anywhere is 403, never an empty list
            raise PermissionDenied()
        archived = request.query_params.get("archived") in ("1", "true")
        programmes = programmes_for(request.user).filter(organization_id=organization_id,
                                                             archived_at__isnull=not archived).annotate(**{
            f"count_{status}_cards": Count("cards", filter=Q(cards__status=status)) for status in CARD_STATUSES
        })
        rows = whole_space_rows(request.user, [row for row in programmes if programmes_on(row.makerspace)])
        return Response(IdProgrammeSerializer(rows, many=True, context={"request": request}).data)

    @extend_schema(tags=TAGS, summary="Create a programme hosted by a space this organisation owns",
                   request=IdProgrammeCreateSerializer,
                   responses={201: IdProgrammeSerializer, **errors(400, 401, 403, 404)})
    def post(self, request, organization_id):
        from django.http import Http404
        from apps.card_designs.switches import programmes_on
        from apps.makerspaces.models import Makerspace
        from apps.organizations.models import Organization
        data = IdProgrammeCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        organization = Organization.objects.filter(pk=organization_id, is_active=True).first()
        space = Makerspace.objects.filter(pk=data.validated_data["makerspace_id"]).first()
        if organization is None or space is None:
            raise Http404  # bare, like the no-standing refusal below: a missing space must read like another space's
        from apps.accounts import rbac
        from apps.accounts.tenant_refusal import has_staff_standing
        if not has_staff_standing(request.user, space.pk):
            raise Http404
        if not programmes_on(space):
            raise Http404
        if not rbac.can(request.user, rbac.Action.MANAGE_ID_PROGRAMMES, space.pk):
            raise PermissionDenied()
        require_space_wide(request.user, space.pk, MANAGE)
        values = {"name": data.validated_data["name"], "preset": data.validated_data.get("preset", "")}
        programme = services.create(request.user, organization, space, values)
        return Response(IdProgrammeSerializer(programme, context={"request": request}).data,
                        status=status.HTTP_201_CREATED)


class ProgrammeDetailView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, summary="Read a programme", request=None,
                   responses={200: IdProgrammeSerializer, **errors(401, 403, 404)})
    def get(self, request, pk):
        return Response(IdProgrammeSerializer(programme_for(request.user, pk), context={"request": request}).data)

    @extend_schema(tags=TAGS, summary="Change a programme's settings or questions", request=ProgrammePatchRequestSerializer,
                   description="Send the `version` you read: a stale one answers 409 `stale_version` with `current`, "
                               "and nothing is written. Without `version` the change is applied as before.",
                   responses={200: IdProgrammeSerializer, 409: ProgrammeStaleVersionSerializer,
                              **errors(400, 401, 403, 404)})
    def patch(self, request, pk):
        from rest_framework.exceptions import ValidationError
        programme = programme_for(request.user, pk, MANAGE)
        expected = request.data.get("version") if isinstance(request.data, dict) else None
        if expected is not None and (not isinstance(expected, str) or len(expected) > 64):
            raise ValidationError({"version": gettext("Send back the version you read.")})
        data = IdProgrammeSerializer(programme, data=request.data, partial=True, context={"request": request})
        data.is_valid(raise_exception=True)
        try:
            programme = services.update(request.user, programme, data.validated_data, expected_version=expected)
        except services.StaleProgrammeVersion as stale:
            return Response({"code": "stale_version",
                             "detail": gettext("Someone else changed this programme. Review the latest settings."),
                             "current": IdProgrammeSerializer(stale.programme, context={"request": request}).data},
                            status=status.HTTP_409_CONFLICT)
        return Response(IdProgrammeSerializer(programme, context={"request": request}).data)

    @extend_schema(tags=TAGS, summary="Delete a programme that never approved a card (else archive it)", request=None,
                   description="A programme that ever approved a card answers 409 `archive_instead`.",
                   responses={204: None, **errors(401, 403, 404, 409)})
    def delete(self, request, pk):
        services.delete(request.user, programme_for(request.user, pk, MANAGE))
        return Response(status=status.HTTP_204_NO_CONTENT)


class ProgrammeDesignView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, summary="The programme's card design (edit it through the card-design routes)",
                   request=None, responses={200: CardDesignSerializer, **errors(401, 403, 404)})
    def get(self, request, pk):
        from apps.card_designs.resolution import get_or_create
        from apps.card_designs.serializers import CardDesignSerializer
        programme = programme_for(request.user, pk, MANAGE)
        design, _created = get_or_create(programme.makerspace, "id_programme", actor=request.user, programme=programme)
        return Response(CardDesignSerializer(design, context={"request": request}).data)


def _approval(programme):
    from apps.card_designs.approval import inherited, level_value
    return {"required": level_value(programme.makerspace, "membership", programme=programme),
            "inherited": inherited(programme.makerspace_id, "membership", programme.organization_id)}


class ProgrammeApprovalView(APIView):
    """The programme level of the approval switch (#136): on, off, or null to follow the
    organisation and then the space. `inherited` is what null currently means."""
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, summary="Whether this programme's design edits need approval (#136)", request=None,
                   responses={200: ApprovalLevelSerializer, **errors(401, 403, 404)})
    def get(self, request, pk):
        return Response(_approval(programme_for(request.user, pk, MANAGE)))

    @extend_schema(tags=TAGS, summary="Set this programme's approval level (true, false, or null to inherit)",
                   request=ApprovalLevelRequestSerializer,
                   responses={200: ApprovalLevelSerializer, **errors(400, 401, 403, 404)})
    def put(self, request, pk):
        from rest_framework.exceptions import ValidationError
        from apps.card_designs.approval import set_level
        from apps.makerspaces.settings_authority import assert_setting_write
        programme = programme_for(request.user, pk, MANAGE)
        message = gettext("Use true, false or null.")
        body = require_object(request.data, "required", message)
        if "required" not in body:
            raise ValidationError({"required": message})
        required = body.get("required")
        if required is not None and type(required) is not bool:
            raise ValidationError({"required": message})
        assert_setting_write(request.user, programme.makerspace, "membership", "card_designs.approval")
        set_level(request.user, programme.makerspace, "membership", required, programme=programme)
        return Response(_approval(programme))
