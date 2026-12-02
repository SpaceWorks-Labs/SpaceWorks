from rest_framework import serializers

from apps.events.badge_templates import MAX_BADGES
from apps.operations.printable_serializers import PositionedElementSerializer, PrintInputSerializer


class BadgeTemplateSerializer(PrintInputSerializer):
    version = serializers.IntegerField(required=False, min_value=1, max_value=2)
    paper_size = serializers.ChoiceField(
        choices=("A4", "LETTER", "custom"), required=False
    )
    orientation = serializers.ChoiceField(
        choices=("portrait", "landscape"), required=False
    )
    # Same ranges as normalize_badge_template, which stays the authority on the combined rules.
    page_width_mm = serializers.FloatField(min_value=100, max_value=500, allow_null=True, required=False)
    page_height_mm = serializers.FloatField(min_value=100, max_value=500, allow_null=True, required=False)
    card_width_mm = serializers.FloatField(min_value=40, max_value=150, required=False)
    card_height_mm = serializers.FloatField(min_value=30, max_value=120, required=False)
    margin_mm = serializers.FloatField(min_value=0, max_value=40, required=False)
    gap_mm = serializers.FloatField(min_value=0, max_value=30, required=False)
    template = serializers.CharField(required=False, max_length=50)
    fields = serializers.ListField(
        child=serializers.CharField(max_length=80), required=False, max_length=12
    )
    font_size_pt = serializers.FloatField(min_value=6, max_value=48, required=False)
    name_font_size_pt = serializers.FloatField(min_value=6, max_value=48, required=False)
    text_align = serializers.ChoiceField(choices=("left", "center"), required=False)
    include_qr = serializers.BooleanField(required=False)
    grid_mm = serializers.FloatField(min_value=0.5, max_value=10, required=False)
    elements = PositionedElementSerializer(many=True, required=False, max_length=12)  # one per selected field (fields max 12)


class BadgePdfRequestSerializer(serializers.Serializer):
    registration_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        allow_empty=False,
        max_length=MAX_BADGES,
    )
    template_override = BadgeTemplateSerializer(allow_null=True, required=False)
    include_attended = serializers.BooleanField(default=False, required=False)
