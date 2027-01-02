"""Read-only shapes for moves this server has signed out."""

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.makerspaces.models import Makerspace

from .models_protocol import MigratedOutHandoff
from .serializers import ReceiptEnvelopeSerializer


class MovedMakerspaceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Makerspace
        fields = ("id", "name", "slug", "archived_at")
        read_only_fields = fields


class MoveSerializer(serializers.ModelSerializer):
    makerspace = MovedMakerspaceSerializer(source="source_tenant", read_only=True)
    pairing_id = serializers.UUIDField(read_only=True)
    migration_id = serializers.UUIDField(source="pairing.migration_id", read_only=True)
    target_fingerprint = serializers.CharField(source="pairing.target_fingerprint", read_only=True)
    receipt_id = serializers.UUIDField(source="source_cutover_receipt_id", read_only=True)
    state = serializers.SerializerMethodField()
    can_recover = serializers.SerializerMethodField()
    reopened_without_receipt = serializers.SerializerMethodField()

    class Meta:
        model = MigratedOutHandoff
        fields = (
            "id", "makerspace", "pairing_id", "migration_id", "archive_digest", "target_deployment_id",
            "target_fingerprint", "state", "migrated_out_at", "reopened_at", "receipt_id", "can_recover",
            "reopened_without_receipt",
        )
        read_only_fields = fields

    @extend_schema_field(serializers.ChoiceField(choices=("migrated_out", "reopened")))
    def get_state(self, obj):
        return "reopened" if obj.reopened_at else "migrated_out"

    def get_can_recover(self, obj) -> bool:
        return obj.reopened_at is None

    def get_reopened_without_receipt(self, obj) -> bool:
        return obj.reopened_at is not None and obj.abort_receipt_id is None


class MovePageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = MoveSerializer(many=True)


class StoredReceiptSerializer(serializers.Serializer):
    receipt = ReceiptEnvelopeSerializer()
