from django.utils.translation import gettext
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import generics, serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, gate_local_space
from apps.makerspaces import archive_requests
from apps.makerspaces.colleague_names import knower
from apps.makerspaces.member_unit_scope import require_space_wide
from apps.makerspaces.models import MakerspaceArchiveRequest
from apps.makerspaces.servability import servable_queryset


class MakerspaceArchiveRequestSerializer(serializers.ModelSerializer):
    requested_by = serializers.PrimaryKeyRelatedField(
        read_only=True, allow_null=True, help_text="Null when the reader, limited to one unit, does not know this person.")
    requested_by_username = serializers.CharField(
        source="requested_by.username",
        read_only=True,
        default=None,
        allow_null=True,
    )
    resolved_by_username = serializers.CharField(
        source="resolved_by.username",
        read_only=True,
        default=None,
        allow_null=True,
    )

    class Meta:
        model = MakerspaceArchiveRequest
        fields = [
            "id",
            "makerspace",
            "requested_by",
            "requested_by_username",
            "requested_at",
            "resolved_by",
            "resolved_by_username",
            "resolved_at",
            "reason",
            "resolution_note",
            "status",
        ]
        read_only_fields = [
            "id",
            "makerspace",
            "requested_by",
            "requested_by_username",
            "requested_at",
            "resolved_by",
            "resolved_by_username",
            "resolved_at",
            "resolution_note",
            "status",
        ]
        extra_kwargs = {
            "reason": {
                "help_text": "Do not include personal data. Maximum 2,000 characters."
            }
        }

    def to_representation(self, row):
        """Staff limited to one unit are told of no person they do not know, by name or id (decision 2375)."""
        data = super().to_representation(row)
        actor = self.context["request"].user
        cache = self.context.setdefault("known_people", {})  # asked once per page
        knows = cache.get(row.makerspace_id)
        if knows is None:
            knows = cache[row.makerspace_id] = knower(actor, row.makerspace_id, rbac.Action.MANAGE_MAKERSPACE)
        for person in ("requested_by", "resolved_by"):
            if not knows(getattr(row, f"{person}_id")):
                data.update({person: None, f"{person}_username": gettext("A colleague")})
        return data

    def validate_reason(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError(gettext("Explain why this makerspace should be archived."))
        return value


class ArchiveRequestErrorSerializer(serializers.Serializer):
    detail = serializers.CharField()
    code = serializers.CharField(required=False)


class ArchiveRequestValidationErrorSerializer(serializers.Serializer):
    """DRF field-keyed errors, which are NOT the `detail`/`code` shape.

    A blank or overlong reason fails in `serializer.is_valid(raise_exception=True)` and comes
    back as `{"reason": ["..."]}`. Declaring every 400 as `ArchiveRequestError` published a
    contract the endpoint does not honour, so a generated client would destructure `detail`
    and find nothing. Follows the `ProvisionSubdomainValidationErrorSerializer` precedent.
    """

    reason = serializers.ListField(child=serializers.CharField(), required=False)


class MakerspaceArchiveRequestListCreateView(generics.ListCreateAPIView):
    permission_classes = [IsActiveStaff]
    serializer_class = MakerspaceArchiveRequestSerializer
    pagination_class = None

    def _makerspace(self):
        # Action-based, NOT `is_space_manager_identity`. That helper documents itself as
        # deliberately not inferring identity from actions, so it refuses a custom role
        # granted MANAGE_MAKERSPACE -- which is exactly the Part L custom-role architecture
        # this project runs on. Authority here is the action, not a built-in role name.
        return gate_local_space(self.request.user, rbac.Action.MANAGE_MAKERSPACE,
                                self.kwargs["makerspace_id"], None, queryset=servable_queryset())

    def get_queryset(self):
        makerspace = self._makerspace()
        return MakerspaceArchiveRequest.objects.filter(makerspace=makerspace).select_related(
            "requested_by", "resolved_by"
        )

    @extend_schema(
        tags=["Admin makerspaces"],
        summary="List archive requests for a makerspace",
        responses={
            200: MakerspaceArchiveRequestSerializer(many=True),
            403: OpenApiResponse(response=ArchiveRequestErrorSerializer),
            404: OpenApiResponse(response=ArchiveRequestErrorSerializer),
        },
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(
        tags=["Admin makerspaces"],
        summary="Request makerspace archival",
        description=(
            "Requires local MANAGE_MAKERSPACE authority on a live makerspace. A platform "
            "superadmin reviews the request through the control-panel lifecycle list."
        ),
        request=MakerspaceArchiveRequestSerializer,
        responses={
            201: MakerspaceArchiveRequestSerializer,
            400: OpenApiResponse(
                response=ArchiveRequestValidationErrorSerializer,
                description="The reason was blank or too long.",
            ),
            403: OpenApiResponse(response=ArchiveRequestErrorSerializer),
            404: OpenApiResponse(response=ArchiveRequestErrorSerializer),
            409: OpenApiResponse(response=ArchiveRequestErrorSerializer,
                                 description="A pending request exists, the cooldown applies, or the space is unavailable."),
        },
    )
    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        makerspace = self._makerspace()
        require_space_wide(request.user, makerspace.pk, rbac.Action.MANAGE_MAKERSPACE)  # decision 2252
        created = archive_requests.create(
            makerspace,
            request.user,
            serializer.validated_data["reason"],
        )
        return Response(
            self.get_serializer(created).data,
            status=status.HTTP_201_CREATED,
        )


class MakerspaceArchiveRequestWithdrawView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Admin makerspaces"],
        summary="Withdraw a pending makerspace archive request",
        request=None,
        responses={
            200: MakerspaceArchiveRequestSerializer,
            403: OpenApiResponse(response=ArchiveRequestErrorSerializer),
            404: OpenApiResponse(response=ArchiveRequestErrorSerializer),
            409: OpenApiResponse(response=ArchiveRequestErrorSerializer),
        },
    )
    def post(self, request, makerspace_id, pk, *args, **kwargs):
        # Same action-based gate as the list/create view above.
        makerspace = gate_local_space(request.user, rbac.Action.MANAGE_MAKERSPACE, makerspace_id, None,
                                      queryset=servable_queryset())
        require_space_wide(request.user, makerspace.pk, rbac.Action.MANAGE_MAKERSPACE)
        archive_request = get_object_or_404(
            MakerspaceArchiveRequest,
            pk=pk,
            makerspace=makerspace,
        )
        withdrawn = archive_requests.withdraw(archive_request, request.user)
        return Response(MakerspaceArchiveRequestSerializer(withdrawn, context={"request": request}).data)
