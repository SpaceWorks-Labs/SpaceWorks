"""How long the write freeze behind one finished migration export still holds."""

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .cutover_authority import source_freeze


class SourceFreezeSerializer(serializers.Serializer):
    source_freeze = serializers.SerializerMethodField()
    source_freeze_seconds_left = serializers.SerializerMethodField()

    @extend_schema_field(serializers.CharField(
        allow_null=True,
        help_text="The write freeze behind this archive: held, expired, stale (the source may have "
                  "changed since; export again) or migrated_out. Null until the export is available."))
    def get_source_freeze(self, obj):
        return source_freeze(obj)[0]

    @extend_schema_field(serializers.IntegerField(
        allow_null=True, help_text="Seconds until the freeze lapses unless renewed. Null unless held."))
    def get_source_freeze_seconds_left(self, obj):
        return source_freeze(obj)[1]
