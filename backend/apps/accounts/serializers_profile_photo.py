from rest_framework import serializers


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
    crop = CropBoxSerializer(required=False, allow_null=True)


class ProfilePhotoSerializer(serializers.Serializer):
    """Plain dict from `views_profile_photo.payload`: the photo's metadata and a short-lived signed URL."""
    has_photo = serializers.BooleanField()
    url = serializers.CharField(allow_null=True)
    consent_at = serializers.DateTimeField(allow_null=True)
    consent_version = serializers.CharField(allow_blank=True)
    updated_at = serializers.DateTimeField(allow_null=True)
    width_px = serializers.IntegerField()
    height_px = serializers.IntegerField()
    crop = CropBoxSerializer(allow_null=True)
