"""OpenAPI shapes for the editable space brand kit (CARD-STUDIO-CANVA lane L4)."""
from rest_framework import serializers

HEX = r"^#[0-9A-Fa-f]{6}$"


class CardLogoColourSerializer(serializers.Serializer):
    hex = serializers.RegexField(r"^#[0-9A-F]{6}$")
    ratio_on_white = serializers.FloatField(help_text="WCAG contrast of this colour as text on white.")
    ratio_on_dark = serializers.FloatField(help_text="WCAG contrast of this colour as text on the dark card ink.")
    aa_text_on_white = serializers.BooleanField(help_text="At least 4.5:1 on white.")
    aa_text_on_dark = serializers.BooleanField(help_text="At least 4.5:1 on the dark card ink.")


class CardBrandKitEditableSerializer(serializers.Serializer):
    makerspace_id = serializers.IntegerField(help_text="The space this kit belongs to (the PUT route's id).")
    makerspace_name = serializers.CharField(help_text="The space name (the logo maker derives initials from it).")
    logo_url = serializers.CharField(allow_null=True, help_text="The space logo's public URL, or null without one.")
    heading_font = serializers.CharField(allow_blank=True, help_text="A card font family, or blank when none is chosen.")
    body_font = serializers.CharField(allow_blank=True)
    saved_colours = serializers.ListField(child=serializers.RegexField(r"^#[0-9A-F]{6}$"), max_length=12)
    revision = serializers.IntegerField(help_text="Send back as `expected_revision`; 0 = nothing saved yet.")
    logo_colours = CardLogoColourSerializer(many=True, help_text="At most 6 colours drawn from the space logo.")


class CardBrandKitUpdateSerializer(serializers.Serializer):
    expected_revision = serializers.IntegerField(min_value=0, help_text="The `revision` you read; 409 when it moved.")
    heading_font = serializers.CharField(required=False, allow_blank=True, max_length=64)
    body_font = serializers.CharField(required=False, allow_blank=True, max_length=64)
    saved_colours = serializers.ListField(child=serializers.CharField(max_length=7), required=False, max_length=12)
