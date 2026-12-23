"""Staff-only private attachment endpoints for machine service requests."""

from django.db.models import Q
from django.utils.translation import gettext
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff
from apps.admin_api.serializers_machine_service import (
    ServiceFileFinalizeSerializer,
    ServiceFileFinalizeResponseSerializer,
    ServiceFilePresignResponseSerializer,
    ServiceFilePresignSerializer,
    ServiceFileUrlSerializer,
)
from apps.admin_api.views_machine_service import _manageable_request
from apps.admin_api.views_machine_service_common import refuse_if_terminal
from apps.evidence.responses import storage_unavailable_response
from apps.evidence.storage import StorageUnavailable
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.machines import role_scope, service_storage
from apps.machines.models import MachineServiceRequest, ServiceRequestFile
from apps.makerspaces.guards import require_module
from apps.makerspaces.member_unit_scope import narrow_user_queryset


FILE_ERRORS = {
    400: OpenApiResponse(ErrorSerializer, description="Invalid upload; invalid_attachment when the job's attachment policy refuses the file, upload_size_required (declare size in bytes on PUT-only storage), upload_limit (file/headroom) or limit_reached (combined storage)."),
    401: OpenApiResponse(description="Authentication required."),
    403: OpenApiResponse(description="Machine management permission required."),
    404: OpenApiResponse(description="Service request or file was not found."),
    409: OpenApiResponse(ErrorSerializer, description="storage_public_images_bytes_quota_reached, or service_invalid_transition (the job is finished; presign and finalize refuse, 1234)."),
    503: OpenApiResponse(description="Private storage is unavailable."),
}


def _manageable_file(actor, pk, *, attached=False):
    visible = get_object_or_404(
        rbac.scope_by_makerspace(
            actor,
            ServiceRequestFile.objects.select_related("makerspace", "machine__makerspace", "service_request"),
            makerspace_field="makerspace_id",
        ),
        pk=pk,
    )
    require_module(visible.makerspace, "machine_service")
    if not rbac.can(actor, rbac.Action.MANAGE_MACHINES, visible.makerspace_id):
        raise PermissionDenied()
    field = "makerspace_id"
    scoped_files = ServiceRequestFile.objects.select_related(
        "makerspace", "machine__makerspace", "service_request__makerspace"
    )
    if attached:
        scoped_files = scoped_files.filter(service_request__isnull=False, attached_at__isnull=False)
    scoped_files = rbac.scope_by_action(
        actor, rbac.Action.MANAGE_MACHINES, scoped_files, field=field,
    )
    # A service file is the requester's uploaded design. It follows the machine that will
    # run it, so a role scoped to the laser cutters cannot pull down printer CAD.
    scoped_files = _narrow_files_to_machine_scope(actor, scoped_files)
    scoped_files = _narrow_files_to_member_scope(actor, scoped_files, visible.makerspace_id)
    return get_object_or_404(scoped_files, pk=visible.pk)


def _narrow_files_to_member_scope(actor, queryset, makerspace_id):
    """Decision 963: a job's file follows its requester, a file not yet on a job follows its uploader."""
    jobs = narrow_user_queryset(MachineServiceRequest.objects.filter(makerspace_id=makerspace_id),
                                actor, makerspace_id, "requester_id", "manage_machines")
    uploads = narrow_user_queryset(ServiceRequestFile.objects.filter(service_request__isnull=True),
                                   actor, makerspace_id, "owner_user_id", "manage_machines")
    uploads = uploads | ServiceRequestFile.objects.filter(service_request__isnull=True, owner_user_id=actor.pk)
    return queryset.filter(Q(service_request__in=jobs) | Q(pk__in=uploads.values("pk")))


def _narrow_files_to_machine_scope(actor, queryset):
    manage_scope = rbac.makerspaces_for_action(actor, rbac.Action.MANAGE_MACHINES)
    if manage_scope is rbac.ALL:
        # Files from multiple makerspaces can reach this helper. ALL describes the
        # action-level tenant grant, so give scoped_related_q concrete ids for its
        # plural resolver.
        manage_scope = set(queryset.values_list("makerspace_id", flat=True).distinct())
    attached = Q(service_request__isnull=False) & role_scope.scoped_service_request_q(
        actor, manage_scope, prefix="service_request__",
    )
    staged_machine = Q(service_request__isnull=True) & role_scope.scoped_related_q(
        actor,
        manage_scope,
        machine_id_paths=("machine_id",),
        type_id_paths=("machine__machine_type_id",),
    )
    # A staged queue upload has neither a machine nor a service-request link.
    staged_queue = Q(service_request__isnull=True, attached_at__isnull=True, machine__isnull=True)
    staged_queue &= role_scope.scoped_related_q(actor, manage_scope, type_id_paths=("queue__machine_type_id",))
    return queryset.filter(attached | staged_machine | staged_queue).distinct()


class MachineServiceFilePresignView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Admin machine service"], summary="Create a service attachment upload URL",
        request=ServiceFilePresignSerializer,
        responses={201: ServiceFilePresignResponseSerializer, **FILE_ERRORS},
    )
    def post(self, request, pk, *args, **kwargs):
        service_request = _manageable_request(request.user, pk)
        refuse_if_terminal(service_request)  # 1190(7)
        serializer = ServiceFilePresignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            upload, presigned = service_storage.create_staged_file(
                service_request, actor=request.user, **serializer.validated_data,
            )
        except StorageUnavailable:
            return storage_unavailable_response()
        return Response({"file_id": upload.pk, "upload": presigned}, status=status.HTTP_201_CREATED)


class MachineServiceFileFinalizeView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Admin machine service"], summary="Finalize a service attachment upload",
        request=ServiceFileFinalizeSerializer,
        responses={201: ServiceFileFinalizeResponseSerializer, **FILE_ERRORS},
    )
    def post(self, request, pk, *args, **kwargs):
        service_request = _manageable_request(request.user, pk)
        refuse_if_terminal(service_request)  # 1190(7): a finished job takes no new attachments
        serializer = ServiceFileFinalizeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            file = service_storage.finalize_file(
                service_request, actor=request.user, **serializer.validated_data,
            )
        except StorageUnavailable:
            return storage_unavailable_response()
        return Response({"file_id": file.pk}, status=status.HTTP_201_CREATED)


class MachineServiceFileUrlView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Admin machine service"], summary="Create a signed service attachment download URL",
        description="The short-lived URL forces an attachment download with a server-generated filename.",
        request=None, responses={200: ServiceFileUrlSerializer, **FILE_ERRORS},
    )
    def get(self, request, pk, *args, **kwargs):
        file = _manageable_file(request.user, pk, attached=True)
        if file.service_request_id is None or file.attached_at is None:
            return Response({"detail": gettext("Attachment is not available.")}, status=status.HTTP_409_CONFLICT)
        try:
            url = service_storage.presigned_job_file_url(file)
        except StorageUnavailable:
            return storage_unavailable_response()
        return Response({"url": url})


class MachineServiceFileDeleteView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Admin machine service"], summary="Delete a staged service attachment",
        request=None, responses={204: None, **FILE_ERRORS},
    )
    def delete(self, request, pk, *args, **kwargs):
        file = _manageable_file(request.user, pk)
        try:
            service_storage.delete_staged_file(file, actor=request.user)
        except StorageUnavailable:
            return storage_unavailable_response()
        return Response(status=status.HTTP_204_NO_CONTENT)
