"""The caller's own account profile photo: read, presign, attach, remove, and a private bytes read.

Account-level (no makerspace in the path): a claim session is tenant-scoped, so every method here refuses it
(`claim_routes_profile_photo`). The picture is private -- only the owner reads it, through a short-lived signed URL
or the `content` route (used to prefill the join form's photo), never a public URL.
"""
from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import profile_photo_storage as photos
from apps.accounts.account_kind_guards import require_member_account
from apps.accounts.serializers_profile_photo import (
    ProfilePhotoFinalizeSerializer, ProfilePhotoPresignSerializer, ProfilePhotoSerializer,
)
from apps.card_designs.serializers_openapi import PhotoUploadSerializer
from apps.constants import PRIVATE_NO_STORE
from apps.evidence.responses import storage_unavailable_response
from apps.evidence.storage import StorageUnavailable
from apps.makerspaces.throttles import MemberImagePresignThrottle
from apps.openapi_errors import errors

TAG = "Member profile"
_ERR = errors(400, 401, 403)


def payload(user):
    photo = photos.photo_for(user)
    crop = None
    if photo is not None and photo.crop_x is not None:
        crop = {"x": photo.crop_x, "y": photo.crop_y, "width": photo.crop_width, "height": photo.crop_height}
    return {
        "has_photo": photo is not None,
        "url": photos.photo_url(photo),
        "consent_at": photo.consent_at if photo else None,
        "consent_version": photo.consent_version if photo else "",
        "consent_locale": photo.consent_locale if photo else "",
        "updated_at": photo.updated_at if photo else None,
        "width_px": photo.width_px if photo else 0,
        "height_px": photo.height_px if photo else 0,
        "crop": crop,
    }


class ProfilePhotoView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [MemberImagePresignThrottle]

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = PRIVATE_NO_STORE
        return response

    def _user(self, request):
        require_member_account(request.user)
        return request.user

    @extend_schema(tags=[TAG], summary="Read my account profile photo", request=None,
                   responses={200: ProfilePhotoSerializer, **_ERR})
    def get(self, request):
        return Response(ProfilePhotoSerializer(payload(self._user(request))).data)

    @extend_schema(tags=[TAG], summary="Create a profile photo upload URL (staging only)",
                   request=ProfilePhotoPresignSerializer,
                   responses={201: PhotoUploadSerializer, **_ERR,
                              429: OpenApiResponse(description="Too many upload requests."),
                              503: OpenApiResponse(description="Storage unavailable.")})
    def post(self, request):
        user = self._user(request)
        data = ProfilePhotoPresignSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            body = photos.presign(user, data.validated_data["content_type"], data.validated_data.get("size"))
        except StorageUnavailable:
            return storage_unavailable_response()
        return Response(body, status=status.HTTP_201_CREATED)

    @extend_schema(tags=[TAG], summary="Attach an uploaded profile photo (requires consent)",
                   description="Send the consent text version and the locale it was shown in; an unknown version "
                               "or locale is a 400 and nothing is stored.",
                   request=ProfilePhotoFinalizeSerializer,
                   responses={200: ProfilePhotoSerializer, **_ERR,
                              503: OpenApiResponse(description="Storage unavailable.")})
    def put(self, request):
        user = self._user(request)
        data = ProfilePhotoFinalizeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            photos.finalize(user, object_key=data.validated_data["object_key"],
                            consent=data.validated_data["consent"], crop=data.validated_data.get("crop"),
                            consent_version=data.validated_data["consent_version"],
                            consent_locale=data.validated_data["consent_locale"])
        except StorageUnavailable:
            return storage_unavailable_response()
        return Response(ProfilePhotoSerializer(payload(user)).data)

    @extend_schema(tags=[TAG], summary="Remove my account profile photo", request=None,
                   responses={200: ProfilePhotoSerializer, **_ERR})
    def delete(self, request):
        user = self._user(request)
        photos.remove(user)
        return Response(ProfilePhotoSerializer(payload(user)).data)


class ProfilePhotoContentView(APIView):
    """The photo's normalised PNG, for the owner's own browser (prefills the join form, no cross-origin fetch)."""
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=[TAG], summary="Download my account profile photo bytes", request=None,
                   responses={(200, "image/png"): OpenApiTypes.BINARY, **errors(401, 403, 404)})
    def get(self, request):
        require_member_account(request.user)
        data = photos.photo_bytes(photos.photo_for(request.user))
        if not data:
            raise NotFound()
        response = HttpResponse(data, content_type="image/png")
        response["Cache-Control"] = "no-store"
        response["Content-Disposition"] = 'inline; filename="profile-photo.png"'
        return response
