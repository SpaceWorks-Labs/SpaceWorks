import json

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.core.input_bounds import bounded_json_dict
from apps.events.feedback_validation import validate_feedback_schema
from apps.events.models import EventAttendanceCertificate
from apps.core.input_bounds import MaxItemsValidator


class FeedbackSurveyWriteSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200)
    thank_you_text = serializers.CharField(
        allow_blank=True,
        default="",
        max_length=2_000,
        required=False,
    )
    questions = serializers.JSONField(validators=[MaxItemsValidator(100)])
    certificate_enabled = serializers.BooleanField(default=False, required=False)
    anonymous = serializers.BooleanField(required=False, help_text=(
        "Collect answers with no link to the person (certificates off and events.anonymous_feedback on). "
        "Omit to keep the current choice. A new form defaults to anonymous when the switch is on and certificates are off."))

    def validate_questions(self, value):
        return validate_feedback_schema(value)


class FeedbackSurveySerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    title = serializers.CharField(read_only=True)
    thank_you_text = serializers.CharField(read_only=True)
    questions = serializers.JSONField(read_only=True)
    is_open = serializers.BooleanField(read_only=True)
    certificate_enabled = serializers.BooleanField(read_only=True)
    anonymous = serializers.BooleanField(read_only=True)
    anonymous_available = serializers.SerializerMethodField(
        help_text="True while the space has events.anonymous_feedback on (the switch can be offered).")
    answered_question_ids = serializers.ListField(
        child=serializers.CharField(), read_only=True,
    )
    opened_at = serializers.DateTimeField(allow_null=True, read_only=True)
    closed_at = serializers.DateTimeField(allow_null=True, read_only=True)
    response_count = serializers.IntegerField(read_only=True, required=False)


    def get_anonymous_available(self, obj) -> bool:
        from apps.makerspaces.platform import feature_enabled
        event = getattr(obj, "event", None)
        return bool(event is not None and feature_enabled(event.makerspace, "events.anonymous_feedback"))


class FeedbackSurveyAdminEnvelopeSerializer(serializers.Serializer):
    survey = FeedbackSurveySerializer(allow_null=True)


class CertificateSummarySerializer(serializers.ModelSerializer):
    kind_title = serializers.SerializerMethodField(help_text="Plain name of the certificate kind, e.g. \"Winner's certificate\".")

    class Meta:
        model = EventAttendanceCertificate
        fields = ("id", "status", "revision", "kind", "kind_title", "issued_at", "rendered_at", "revoked_at")
        read_only_fields = fields

    def get_kind_title(self, obj) -> str:
        from apps.events.certificates.merge import kind_title
        return kind_title(obj.kind)


class FeedbackResponseSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    answers = serializers.SerializerMethodField()
    created_at = serializers.DateTimeField(read_only=True)
    identity = serializers.SerializerMethodField()
    certificate = serializers.SerializerMethodField()

    @extend_schema_field(serializers.JSONField())
    def get_answers(self, obj):
        return json.loads(obj.answers_snapshot)

    @extend_schema_field(serializers.DictField(allow_null=True))
    def get_identity(self, obj):
        if obj.registration_id is None:
            return None
        return {
            "registration_id": obj.registration_id,
            "name": obj.registration.name,
            "email": obj.registration.email,
        }

    @extend_schema_field(CertificateSummarySerializer(allow_null=True))
    def get_certificate(self, obj):
        certificate = max(obj.certificates.all(), key=lambda item: item.revision, default=None)
        return None if certificate is None else CertificateSummarySerializer(certificate).data


class FeedbackResponseListSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = FeedbackResponseSerializer(many=True)


class FeedbackFormSerializer(serializers.Serializer):
    event = serializers.DictField(read_only=True)
    survey = FeedbackSurveySerializer(read_only=True)
    mode = serializers.ChoiceField(choices=("anonymous", "certificate", "identified"), read_only=True)
    requires_auth = serializers.BooleanField(read_only=True)
    certificate = CertificateSummarySerializer(allow_null=True, read_only=True, required=False)


class FeedbackSubmissionSerializer(serializers.Serializer):
    answers = bounded_json_dict(200, required=False, default=dict)
    email = serializers.EmailField(required=False, max_length=254)


class FeedbackSubmissionResponseSerializer(serializers.Serializer):
    thank_you_text = serializers.CharField()
    certificate = CertificateSummarySerializer(allow_null=True)


class CertificateDownloadSerializer(serializers.Serializer):
    url = serializers.URLField()
    expires_at = serializers.DateTimeField()


class CertificateRevokeSerializer(serializers.Serializer):
    reason = serializers.ChoiceField(
        choices=(EventAttendanceCertificate.RevocationReason.STAFF_REVOKED,),
    )


class AttendanceCorrectionResponseSerializer(serializers.Serializer):
    registration_id = serializers.IntegerField()
    status = serializers.CharField()
    revoked_certificates = serializers.IntegerField()
