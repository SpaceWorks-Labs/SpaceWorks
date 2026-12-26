"""Decision 989: a reviewer opens one file an applicant attached to their join request.

Same authority chain as every other action on a request: it must be visible through `manage_members` in its space,
inside the actor's unit scope (404 outside it), the membership module on, and the file must belong to THIS request and
be attached. The answer is a short-lived signed URL, never the bytes; every open is audited (question key only).
"""
from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff
from apps.admin_api.views_member_memberships import ERRORS, _makerspace
from apps.audit import services as audit
from apps.core.lock_order import lock_makerspaces
from apps.evidence import storage
from apps.evidence.responses import storage_unavailable_response
from apps.makerspaces import application_files_serve as serve
from apps.makerspaces.member_unit_scope import require_request_in_scope
from apps.makerspaces.membership_gating import require_module_for_request
from apps.makerspaces.models import MembershipApplicationFile as File, MembershipRequest
from apps.makerspaces.views_application_files import FileLinkSerializer


class AdminRequestFileView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Admin memberships"], summary="A short-lived download link for a file on a join request",
        description="Requires manage_members in this makerspace and the request inside the actor's unit scope "
                    "(404 outside it). The link expires in minutes and forces a download. Audited as "
                    "membership.application_file_viewed.",
        responses={200: FileLinkSerializer, **ERRORS})
    def get(self, request, pk, asset_id):
        item = get_object_or_404(rbac.scope_by_visibility_or_action(
            request.user, rbac.Action.MANAGE_MEMBERS, MembershipRequest.objects.select_related("makerspace")), pk=pk)
        require_request_in_scope(request.user, item, rbac.Action.MANAGE_MEMBERS)
        makerspace = _makerspace(request.user, item.makerspace_id)
        require_module_for_request(makerspace, item)
        row = get_object_or_404(File, pk=asset_id, request=item, makerspace=makerspace, state=File.State.ATTACHED)
        try:
            link = serve.signed_link(row)
        except storage.StorageUnavailable:
            return storage_unavailable_response()
        with transaction.atomic():
            lock_makerspaces((makerspace.pk,), role="write")
            audit.record(request.user, "membership.application_file_viewed", makerspace=makerspace, target=item,
                         meta={"question": row.question_id})
        return Response(link)
