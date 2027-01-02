from rest_framework import serializers

from apps.accounts.profile_photo_storage import PROFILE_PHOTO_CONSENT_VERSIONS
from config.locale_registry import django_languages


class ProfilePhotoPresignSerializer(serializers.Serializer):
    """Declare the size in bytes; PUT-only storage requires it (400 upload_size_required)."""
    size = serializers.IntegerField(required=False, min_value=1)
    content_type = serializers.CharField(max_length=64)


class CropBoxSerializer(serializers.Serializer):
    """The client's crop as fractions (0..1) of the original picture; kept for re-editing, never trusted to cut."""
    x = serializers.FloatField(min_value=0, max_value=1)
    y = serializers.FloatField(min_value=0, max_value=1)
    width = serializers.FloatField(min_value=0.0001, max_value=1)
    height = serializers.FloatField(min_value=0.0001, max_value=1)


class ProfilePhotoFinalizeSerializer(serializers.Serializer):
    object_key = serializers.CharField(max_length=300)
    consent = serializers.BooleanField()
    # Decision 2099: the consent text version and the language it was shown in. Required: only the web calls this.
    consent_version = serializers.ChoiceField(choices=sorted(PROFILE_PHOTO_CONSENT_VERSIONS))
    consent_locale = serializers.ChoiceField(choices=django_languages())
    crop = CropBoxSerializer(required=False, allow_null=True)


class ProfilePhotoSerializer(serializers.Serializer):
    """Plain dict from `views_profile_photo.payload`: the photo's metadata and a short-lived signed URL."""
    has_photo = serializers.BooleanField()
    url = serializers.CharField(allow_null=True)
    consent_at = serializers.DateTimeField(allow_null=True)
    consent_version = serializers.CharField(allow_blank=True)
    consent_locale = serializers.CharField(allow_blank=True)
    updated_at = serializers.DateTimeField(allow_null=True)
    width_px = serializers.IntegerField()
    height_px = serializers.IntegerField()
    crop = CropBoxSerializer(allow_null=True)
