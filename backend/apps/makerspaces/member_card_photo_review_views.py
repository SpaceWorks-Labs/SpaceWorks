"""JOIN-D: the staff decision on a member-supplied card photo, and the holder's "use my profile photo".

* `POST admin/member-cards/<pk>/photo-review` -- approve or reject a PENDING photo. Authority is
  `MANAGE_MEMBER_CARDS` through `rbac.scope_by_action` (a card of another space is a 404), and the actor's member-unit
  scope narrows it further (`member_unit_scope`): a unit-scoped manager cannot decide a card outside their units.
  Pending rows stay decidable even after `cards.photo_approval` is switched off, so nothing waits forever.
* `POST member/makerspaces/<id>/member-card/photo/from-profile` -- the holder copies their account profile photo
  onto their OWN card. The card keeps its own consent (this space's, version-stamped) and its own bytes: erasing
  or replacing the profile photo later never touches the card, and the card's revoke/redact never touches the profile.
"""
import uuid

from django.http import Http404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from django.utils.translation import gettext

from apps.accounts import profile_photo_storage
from apps.accounts import rbac
from apps.accounts.pii_presentation import require_pii_access
from apps.evidence import storage
from apps.evidence.responses import storage_unavailable_response
from apps.evidence.storage import StorageUnavailable
from apps.makerspaces import member_card_photo_review as review
from apps.makerspaces import member_card_storage
from apps.makerspaces.guards import require_module
from apps.makerspaces.limits import check_upload_headroom
from apps.makerspaces.member_card_admin_views import _card_for
from apps.makerspaces.member_card_serializers import (
    MemberCardAdminSerializer, MemberCardSerializer, PhotoConsentRecordSerializer,
)
from apps.makerspaces.member_card_views import OwnMemberCardMixin
from apps.makerspaces.throttles import MemberImagePresignThrottle
from apps.openapi_errors import errors
from apps.presence.guard import MemberPresenceRequired


class PhotoReviewSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=("approve", "reject"))
    note = serializers.CharField(max_length=300, required=False, allow_blank=True)


class FromProfileSerializer(PhotoConsentRecordSerializer):
    consent = serializers.BooleanField()


class PhotoToReviewSerializer(serializers.Serializer):
    photo_review_state = serializers.CharField()
    photo_url = serializers.CharField(allow_null=True, help_text="Short-lived signed URL; never stored or public.")


class MemberCardPhotoReviewView(APIView):
    permission_classes = [IsAuthenticated]

    def _card(self, request, pk):
        card = _card_for(request.user, rbac.Action.MANAGE_MEMBER_CARDS, pk)
        if card.membership is None:
            raise Http404()
        return card

    @extend_schema(tags=["Admin memberships"], summary="See the member-supplied card photo to review", request=None,
                   responses={200: PhotoToReviewSerializer, **errors(401, 403, 404)})
    def get(self, request, pk):
        card = self._card(request, pk)
        require_pii_access(request.user, card.makerspace_id)
        response = Response({"photo_review_state": card.photo_review_state,
                             "photo_url": member_card_storage.photo_url(card, allow_pending=True)})
        response["Cache-Control"] = "no-store"
        return response

    @extend_schema(tags=["Admin memberships"], summary="Approve or reject a member-supplied card photo",
                   request=PhotoReviewSerializer, responses={200: MemberCardAdminSerializer, **errors(400, 401, 403, 404)})
    def post(self, request, pk):
        card = self._card(request, pk)
        data = PhotoReviewSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        card = review.decide(request.user, card, data.validated_data["decision"], data.validated_data.get("note", ""))
        return Response(MemberCardAdminSerializer(card, context={"request": request}).data)


class MemberCardPhotoFromProfileView(OwnMemberCardMixin):
    throttle_classes = [MemberImagePresignThrottle]

    @extend_schema(tags=["Member profile"], summary="Use my profile photo for my member card",
                   request=FromProfileSerializer,
                   responses={200: MemberCardSerializer, **errors(400, 401, 403, 404, 503)})
    def post(self, request, makerspace_id):
        try:
            card = self.card(request, makerspace_id)
        except MemberPresenceRequired:
            raise NotFound() from None
        require_module(card.makerspace, "membership")
        if not review.profile_copy_on(card.makerspace):
            raise Http404()
        data = FromProfileSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        if not data.validated_data["consent"]:
            raise ValidationError({"consent": gettext("A photo needs the member's consent to be stored.")})
        photo = profile_photo_storage.photo_for(request.user)
        if photo is None:
            raise ValidationError({"detail": gettext("You have no profile photo to copy yet.")})
        try:
            raw = profile_photo_storage.photo_bytes(photo)
            if not raw:
                raise ValidationError({"detail": gettext("Your profile photo could not be read; upload it again.")})
            check_upload_headroom(card.makerspace)
            # The copy rides the ordinary card-photo path: staged under the card's own key namespace, then promoted
            # once by `finalize_photo` (which re-encodes it, charges the space, stamps THIS space's consent).
            key = f"member-cards/{card.makerspace_id}/{uuid.uuid4().hex}"
            member_card_storage._write_photo(storage.staging_key(key), raw)
            try:
                card = member_card_storage.finalize_photo(
                    request.user, card, object_key=key, content_type="image/png", consent=True, source="profile",
                    **data.consent_record())
            except Exception:
                storage.delete_object(storage.staging_key(key))  # a refused copy leaves nothing staged behind
                raise
        except StorageUnavailable:
            return storage_unavailable_response()
        return Response(MemberCardSerializer(card).data)
