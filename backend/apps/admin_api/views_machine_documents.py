from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.hardware_requests.exceptions import ErrorSerializer

from apps.admin_api.machine_access import (
    refuse_if_retired,
    resolve_machine,
    resolve_machine_document,
)
from apps.admin_api.permissions import IsActiveStaff
from apps.evidence.responses import storage_unavailable_response
from apps.evidence.storage import StorageUnavailable
from apps.machines import access, services, storage
from apps.machines.serializers import (
    DocumentFinalizeSerializer,
    DocumentPresignSerializer,
    MachineDocumentSerializer,
)
from apps.makerspaces.guards import require_module
from apps.card_designs.serializers_openapi import StagedUploadSerializer


class DocumentUploadResponseSerializer(serializers.Serializer):
    object_key = serializers.CharField()
    upload = StagedUploadSerializer()


class SignedUrlSerializer(serializers.Serializer):
    url = serializers.URLField()


def _resolved_machine(user, pk):
    machine = resolve_machine(user, pk)
    require_module(machine.makerspace_id, 'machines')
    return machine


def _resolved_document(user, pk):
    document = resolve_machine_document(user, pk)
    require_module(document.machine.makerspace_id, 'machines')
    return document


class MachineDocumentPresignView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=['Admin machines'],
        summary='Create a machine document upload URL',
        request=DocumentPresignSerializer,
        responses={
            403: OpenApiResponse(description="Staff in this makerspace without manage_machines (593(1), 744). An unknown machine, one outside your scope, a foreign makerspace or a non-staff caller answers 404."),
            201: OpenApiResponse(DocumentUploadResponseSerializer, description='Machine document upload details.'),
            400: OpenApiResponse(ErrorSerializer, description="Invalid upload; invalid_choice for a doc_type other than manual or sop, upload_size_required (PUT-only storage), upload_limit (file/headroom) or limit_reached (combined storage)."),
            409: OpenApiResponse(ErrorSerializer, description="storage_public_images_bytes_quota_reached, or machine_retired (the machine is retired)."),
            503: OpenApiResponse(
                ErrorSerializer, description='storage_unavailable: Machine document storage is unavailable.'
            ),
        },
    )
    def post(self, request, pk, *args, **kwargs):
        machine = _resolved_machine(request.user, pk)
        if not access.can_manage_machine(request.user, machine):
            raise PermissionDenied()
        refuse_if_retired(machine)  # 1136(a), 1190
        serializer = DocumentPresignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        content_type = storage.canonical_mime(data['content_type'], data['filename'])
        ext = storage.ext_for(content_type, data['filename'])
        object_key = storage.machine_object_key(machine.makerspace_id, ext)
        from apps.makerspaces.limits import check_upload_headroom
        check_upload_headroom(machine.makerspace)  # #234: refuse before the upload when storage is full
        try:
            upload = storage.presigned_upload(object_key, content_type, **({"exact_bytes": serializer.validated_data.get("size")} if serializer.validated_data.get("size") is not None else {}))
        except StorageUnavailable:
            return storage_unavailable_response()
        return Response(
            {'object_key': object_key, 'upload': upload},
            status=status.HTTP_201_CREATED,
        )


class MachineDocumentsView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=['Admin machines'],
        summary='List machine documents',
        request=None,
        responses={403: OpenApiResponse(description="Staff in this makerspace without manage_machines (593(1), 744). An unknown machine, one outside your scope, a foreign makerspace or a non-staff caller answers 404."), 200: MachineDocumentSerializer(many=True)},
    )
    def get(self, request, pk, *args, **kwargs):
        machine = _resolved_machine(request.user, pk)
        if not access.can_manage_machine(request.user, machine):
            raise PermissionDenied()
        return Response(
            MachineDocumentSerializer(machine.documents.all(), many=True).data
        )

    @extend_schema(
        tags=['Admin machines'],
        summary='Finalize a machine document upload',
        request=DocumentFinalizeSerializer,
        responses={
            403: OpenApiResponse(description="Staff in this makerspace without manage_machines (593(1), 744). An unknown machine, one outside your scope, a foreign makerspace or a non-staff caller answers 404."),
            201: MachineDocumentSerializer,
            400: OpenApiResponse(ErrorSerializer, description="Invalid upload; invalid_choice for a doc_type other than manual or sop, upload_size_required (PUT-only storage), upload_limit (file/headroom) or limit_reached (combined storage)."),
            409: OpenApiResponse(ErrorSerializer, description="storage_public_images_bytes_quota_reached, or machine_retired (the machine is retired; 1234)."),
            503: OpenApiResponse(
                ErrorSerializer, description='storage_unavailable: Machine document storage is unavailable.'
            ),
        },
    )
    def post(self, request, pk, *args, **kwargs):
        machine = _resolved_machine(request.user, pk)
        if not access.can_manage_machine(request.user, machine):
            raise PermissionDenied()
        refuse_if_retired(machine)  # 1136(a), 1190: attaching is a write
        serializer = DocumentFinalizeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            document = services.attach_document(
                machine,
                request.user,
                data['object_key'],
                data['doc_type'],
                data['original_filename'],
            )
        except StorageUnavailable:
            return storage_unavailable_response()
        return Response(
            MachineDocumentSerializer(document).data,
            status=status.HTTP_201_CREATED,
        )


class MachineDocumentUrlView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=['Admin machines'],
        summary='Create a signed machine document download URL',
        request=None,
        responses={
            403: OpenApiResponse(description="Staff in this makerspace without manage_machines (593(1), 744). An unknown machine, one outside your scope, a foreign makerspace or a non-staff caller answers 404."),
            200: OpenApiResponse(SignedUrlSerializer, description='Signed attachment URL with the document filename.'),
            503: OpenApiResponse(
                ErrorSerializer, description='storage_unavailable: Machine document storage is unavailable.'
            ),
        },
    )
    def get(self, request, pk, *args, **kwargs):
        document = _resolved_document(request.user, pk)
        if not access.can_manage_machine(request.user, document.machine):
            raise PermissionDenied()
        try:
            url = storage.presigned_get_url(document.object_key, filename=document.original_filename or f"machine-document-{document.pk}")
        except StorageUnavailable:
            return storage_unavailable_response()
        return Response({'url': url})


class MachineDocumentDeleteView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=['Admin machines'],
        summary='Delete a machine document',
        request=None,
        responses={
            403: OpenApiResponse(description="Staff in this makerspace without manage_machines (593(1), 744). An unknown machine, one outside your scope, a foreign makerspace or a non-staff caller answers 404."),
            409: OpenApiResponse(ErrorSerializer, description="machine_retired: the machine is retired (1234)."),
            204: None,
            503: OpenApiResponse(ErrorSerializer, description='storage_unavailable: Machine document storage is unavailable.'),
        },
    )
    def delete(self, request, pk, *args, **kwargs):
        document = _resolved_document(request.user, pk)
        machine = document.machine
        if not access.can_manage_machine(request.user, machine):
            raise PermissionDenied()
        refuse_if_retired(machine)  # 1136(a), 1190: as image DELETE
        try:
            services.remove_document(machine, request.user, document)
        except StorageUnavailable:
            return storage_unavailable_response()
        return Response(status=status.HTTP_204_NO_CONTENT)
