"""Holder photo upload (programme and event cards), clean-up jobs, and wallet passes.

Member-card photos keep `member/makerspaces/<id>/member-card/photo`; the clean-up and
wallet routes serve all three kinds.
"""
from django.conf import settings
from django.utils.translation import gettext, gettext_lazy
from django.db import transaction
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.core.lock_order import lock_makerspace
from apps.evidence.responses import storage_unavailable_response
from apps.evidence.storage import StorageUnavailable
from apps.openapi_errors import errors
from apps.hardware_requests.exceptions import ErrorSerializer
from config.locale_registry import django_languages

from .serializers_openapi import PhotoDecisionResultSerializer, PhotoSetSerializer, PhotoUploadSerializer

from . import jobs, photo_cleanup, photos
from .holder_access import own_card
from .models import CardJob
from .serializers import CardJobLinkSerializer, CardJobSerializer

UPLOAD_ERRORS = {
    400: OpenApiResponse(ErrorSerializer, description="Invalid upload; upload_size_required (declare size in bytes on PUT-only storage), upload_limit (file/headroom) or limit_reached (combined storage)."),
    409: OpenApiResponse(ErrorSerializer, description="storage_public_images_bytes_quota_reached."),
}

TAGS = ["My cards"]
PHOTO_ACTIONS = {"programme_card": "id_programme.card_photo_updated", "event_card": "event_card.photo_updated"}


class PhotoPresignSerializer(serializers.Serializer):
    """Declare size in bytes; PUT-only storage requires it (400 upload_size_required)."""
    size = serializers.IntegerField(required=False, min_value=1)
    content_type = serializers.ChoiceField(choices=("image/png", "image/jpeg", "image/webp"))


class PhotoFinalizeSerializer(serializers.Serializer):
    object_key = serializers.CharField(max_length=300)
    consent = serializers.BooleanField()
    # Decision 2099: the consent text version and the language it was shown in; absent = current version and "".
    consent_version = serializers.ChoiceField(
        choices=sorted(photos.CARD_PHOTO_CONSENT_VERSIONS), required=False,
        error_messages={"invalid_choice": gettext_lazy("This consent text is out of date. Reload and agree again.")})
    consent_locale = serializers.ChoiceField(choices=django_languages(), required=False)


class JobRefSerializer(serializers.Serializer):
    job_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807)


class HolderPhotoAttachThrottle(ScopedRateThrottle):
    def allow_request(self, request, view):
        throttle_presign = getattr(settings, "CARD_HOLDER_PHOTO_PRESIGN_THROTTLE_ENABLED", False)
        if request.method == "PUT" or (request.method == "POST" and throttle_presign):
            return super().allow_request(request, view)
        return True


class MyCardPhotoView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [HolderPhotoAttachThrottle]
    throttle_scope = "id_join_upload"  # attaching decodes and re-encodes the image: 12/hour

    def _card(self, request, kind, card_id):
        if kind not in PHOTO_ACTIONS:
            raise NotFound()
        return _locked_holder(request.user, kind, card_id)

    @extend_schema(tags=TAGS, summary="Start a card photo upload (staging presign only)",
                   request=PhotoPresignSerializer, responses={201: PhotoUploadSerializer, **errors(401, 404, 429, 503), **UPLOAD_ERRORS})
    @transaction.atomic
    def post(self, request, kind, card_id):
        card = self._card(request, kind, card_id)
        data = PhotoPresignSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            upload = photos.presign(card, data.validated_data["content_type"],
                                    size=data.validated_data.get("size"), actor=request.user)
            return Response(upload, status=status.HTTP_201_CREATED)
        except StorageUnavailable:
            return storage_unavailable_response()

    @extend_schema(tags=TAGS, summary="Attach the uploaded photo (needs consent; re-encoded, metadata stripped)",
                   request=PhotoFinalizeSerializer, responses={200: PhotoSetSerializer, **errors(401, 404, 503), **UPLOAD_ERRORS})
    def put(self, request, kind, card_id):
        with transaction.atomic():  # authority under lock, then released: `finalize` checks again
            card = self._card(request, kind, card_id)
        data = PhotoFinalizeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            photos.finalize(request.user, kind, card, object_key=data.validated_data["object_key"],
                            consent=data.validated_data["consent"],
                            consent_version=data.validated_data.get("consent_version", photos.CARD_PHOTO_CONSENT_VERSION),
                            consent_locale=data.validated_data.get("consent_locale", ""))
        except StorageUnavailable:
            return storage_unavailable_response()
        return Response({"photo_set": True})

    @extend_schema(tags=TAGS, summary="Remove my card photo", request=None,
                   responses={200: PhotoSetSerializer, **errors(401, 404)})
    @transaction.atomic
    def delete(self, request, kind, card_id):
        card = self._card(request, kind, card_id)
        photos.remove(request.user, kind, card)
        return Response({"photo_set": False})


def _locked_holder(actor, kind, card_id):
    _spec, card = own_card(actor, kind, card_id)
    lock_makerspace(card.makerspace_id, role="write", no_key=True)
    return own_card(actor, kind, card_id, write=True)[1]


class MyCardPhotoCleanupView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, summary="Ask for a background clean-up of my photo (a job; nothing changes yet)",
                   request=None, responses={201: CardJobSerializer, **errors(400, 401, 404)})
    @transaction.atomic
    def post(self, request, kind, card_id):
        card = _locked_holder(request.user, kind, card_id)
        return Response(CardJobSerializer(photo_cleanup.request(request.user, kind, card)).data, status=201)


class MyCardPhotoDecisionView(APIView):
    permission_classes = [IsAuthenticated]
    accept = True

    @extend_schema(tags=TAGS, summary="Use the cleaned photo (the original is deleted)", request=JobRefSerializer,
                   responses={200: PhotoDecisionResultSerializer, **errors(400, 401, 404),
                              409: OpenApiResponse(ErrorSerializer, description="card_photo_changed.")})
    def post(self, request, kind, card_id):
        # Authority under lock, then released: `accept` and `discard` check again and hold no lock over storage.
        with transaction.atomic():
            card = _locked_holder(request.user, kind, card_id)
        data = JobRefSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        job = jobs.get_any(request.user, data.validated_data["job_id"])
        if (job.kind != CardJob.Kind.PHOTO_CLEANUP or jobs.holder_kind(job) != kind
                or job.makerspace_id != card.makerspace_id or job.targets != [card.pk]):
            raise NotFound()
        if self.accept:
            photo_cleanup.accept(request.user, kind, card, job)
        else:
            try:
                photo_cleanup.discard(request.user, job)
            except StorageUnavailable:
                return storage_unavailable_response()
        return Response({"accepted": self.accept})


class MyCardPhotoDiscardView(MyCardPhotoDecisionView):
    accept = False

    @extend_schema(tags=TAGS, summary="Keep my original photo and discard the cleaned one", request=JobRefSerializer,
                   responses={200: PhotoDecisionResultSerializer, **errors(400, 401, 404, 503)})
    def post(self, request, kind, card_id):
        return super().post(request, kind, card_id)


class MyCardWalletView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, summary="Add my card to Apple or Google Wallet (a job; poll it)", request=None,
                   responses={201: CardJobSerializer, **errors(400, 401, 404),
                              409: OpenApiResponse(ErrorSerializer, description="wallet_passes_quota_reached.")})
    def post(self, request, kind, card_id, platform):
        from .wallet.service import request_pass
        spec, card = own_card(request.user, kind, card_id, staff_ok=True)
        if spec.standing(card) != "valid":
            raise ValidationError({"detail": gettext("Only a valid card can go into a wallet.")})
        _row, job = request_pass(request.user, kind, card, platform)
        return Response(CardJobSerializer(job).data, status=201)


class MyCardJobView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, summary="One of my card jobs (photo clean-up or wallet pass)", request=None,
                   responses={200: CardJobSerializer, **errors(401, 404)})
    def get(self, request, pk):
        return Response(CardJobSerializer(jobs.get_any(request.user, pk)).data)


class MyCardJobResultView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, summary="A short-lived link to my job's file (cleaned photo or pass)", request=None,
                   responses={200: CardJobLinkSerializer, **errors(400, 401, 403, 404, 503), **UPLOAD_ERRORS})
    def get(self, request, pk):
        try:
            response = Response({"url": jobs.result_link(request.user, pk)})
            response["Cache-Control"] = "no-store"
            return response
        except StorageUnavailable:
            return storage_unavailable_response()
