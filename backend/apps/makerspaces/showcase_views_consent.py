"""The person's side of being put on a project: notices, invitations, blocks (SECURITY-REVIEW-JOIN F-4).

Mounted under `/api/v1/member/project-notices`. The caller is always `request.user`; nothing takes a person id.
"""
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response

from . import showcase_teammate_consent as consent
from .account_profile_views import ERRORS, AccountOwnerView
from .showcase_views import PROJECT_ERRORS, TAG
from apps.constants import PRIVATE_NO_STORE_HEADERS


class ProjectNoticesSerializer(serializers.Serializer):
    invites = serializers.ListField(child=serializers.DictField())
    added = serializers.ListField(child=serializers.DictField())
    blocks = serializers.ListField(child=serializers.DictField())


class ProjectNoticesView(AccountOwnerView):
    @extend_schema(tags=[TAG], summary="My project notices: invitations, projects I was added to, my blocks",
                   request=None, responses={200: ProjectNoticesSerializer, **ERRORS})
    def get(self, request):
        return Response(ProjectNoticesSerializer(consent.notices(self.actor(request))).data)

    @extend_schema(tags=[TAG], summary="Mark the projects I was added to as seen", request=None,
                   responses={204: None, **ERRORS})
    def post(self, request):
        consent.mark_seen(self.actor(request))
        return Response(status=204)


class ProjectInviteView(AccountOwnerView):
    @extend_schema(tags=[TAG], summary="Accept a project invitation (a minor also needs guardian consent)",
                   request=None, responses={204: None, **PROJECT_ERRORS})
    def post(self, request, pk):
        consent.accept_invite(self.actor(request), pk)
        return Response(status=204)

    @extend_schema(tags=[TAG], summary="Decline an invitation; that owner can no longer add me",
                   request=None, responses={204: None, **ERRORS})
    def delete(self, request, pk):
        consent.decline_invite(self.actor(request), pk)
        return Response(status=204)


class PendingProjectInviteSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    account_id = serializers.IntegerField()
    display_name = serializers.CharField()
    created_at = serializers.DateTimeField()


class PendingProjectInvitesView(AccountOwnerView):
    @extend_schema(tags=[TAG], summary="List pending invitations to a project I own", request=None,
                   responses={200: PendingProjectInviteSerializer(many=True), **ERRORS})
    def get(self, request, pk):
        rows = consent.pending_invites(self.actor(request), pk)
        return Response(PendingProjectInviteSerializer(rows, many=True).data,
                        headers=PRIVATE_NO_STORE_HEADERS)


class PendingProjectInviteView(AccountOwnerView):
    @extend_schema(tags=[TAG], summary="Cancel a pending invitation to a project I own", request=None,
                   responses={204: None, **ERRORS})
    def delete(self, request, pk, invite_id):
        consent.cancel_invite(self.actor(request), pk, invite_id)
        return Response(status=204)


class TeammateBlockView(AccountOwnerView):
    @extend_schema(tags=[TAG], summary="Lift my block so this owner can add me to projects again",
                   request=None, responses={204: None, **ERRORS})
    def delete(self, request, owner_id):
        consent.lift_block(self.actor(request), owner_id)
        return Response(status=204)
