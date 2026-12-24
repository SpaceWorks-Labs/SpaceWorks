"""Decision 960 (item 4): request and response shapes of the grouping staff routes (all documented in OpenAPI)."""
from rest_framework import serializers

from apps.groupings.models import GroupingDimension


class GroupingValueSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    dimension_id = serializers.IntegerField()
    parent_id = serializers.IntegerField(allow_null=True)
    name = serializers.CharField()
    slug = serializers.CharField()
    path = serializers.CharField(help_text='Slug path, e.g. "/south/kochi/". A subtree is every path with this prefix.')
    sort_order = serializers.IntegerField()
    archived = serializers.BooleanField()


class GroupingDimensionSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    slug = serializers.CharField()
    kind = serializers.ChoiceField(choices=GroupingDimension.Kind.choices)
    ask_on_join = serializers.BooleanField()
    required_on_join = serializers.BooleanField()
    sort_order = serializers.IntegerField()
    archived = serializers.BooleanField()
    values = GroupingValueSerializer(many=True)


class GroupingDimensionListSerializer(serializers.Serializer):
    dimensions = GroupingDimensionSerializer(many=True)
    scoped_dimension_ids = serializers.ListField(
        child=serializers.IntegerField(),
        help_text="Dimensions the caller is confined in (their grouping scope); empty when unscoped.")


class DimensionCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=80)
    kind = serializers.ChoiceField(choices=GroupingDimension.Kind.choices, default="list")
    ask_on_join = serializers.BooleanField(default=False)
    required_on_join = serializers.BooleanField(default=False)
    sort_order = serializers.IntegerField(min_value=0, max_value=100000, default=0)


class DimensionUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=80, required=False)
    ask_on_join = serializers.BooleanField(required=False)
    required_on_join = serializers.BooleanField(required=False)
    sort_order = serializers.IntegerField(min_value=0, max_value=100000, required=False)


class ValueCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=80)
    parent_id = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    sort_order = serializers.IntegerField(min_value=0, max_value=100000, default=0)


class ValueUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=80, required=False)
    sort_order = serializers.IntegerField(min_value=0, max_value=100000, required=False)


class MemberGroupingsWriteSerializer(serializers.Serializer):
    values = serializers.DictField(
        child=serializers.IntegerField(allow_null=True, min_value=1, max_value=2**63 - 1),
        help_text="{dimension id: value id}; null clears that dimension. Dimensions not listed are untouched.")

    def validate_values(self, values):
        from django.utils.translation import gettext
        from apps.core.ascii_int import ascii_int
        from apps.groupings.services import MAX_DIMENSIONS

        if len(values) > MAX_DIMENSIONS:
            raise serializers.ValidationError(gettext("Too many grouping dimensions."), code="grouping_dimension_limit")
        parsed = {}
        for key, value in values.items():
            dimension = ascii_int(key) if len(key) <= 19 else None
            if dimension is None or dimension in parsed:
                raise serializers.ValidationError(gettext("Use distinct, positive dimension IDs."),
                                                  code="invalid_dimension_id")
            parsed[dimension] = value
        return parsed


class MemberGroupingsSerializer(serializers.Serializer):
    membership_id = serializers.IntegerField()
    values = serializers.DictField(child=GroupingValueSerializer(), help_text="{dimension id: value}")


class StaffScopeSerializer(serializers.Serializer):
    value_ids = serializers.ListField(child=serializers.IntegerField(min_value=1), max_length=200)


class StaffScopeResultSerializer(serializers.Serializer):
    membership_id = serializers.IntegerField()
    value_ids = serializers.ListField(child=serializers.IntegerField())


class SmartGroupWriteSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=80)
    description = serializers.CharField(max_length=240, required=False, allow_blank=True, default="")
    definition = serializers.JSONField(help_text="Condition tree: {all|any|not} nodes over leaf conditions.")


class SmartGroupPatchSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=80, required=False)
    description = serializers.CharField(max_length=240, required=False, allow_blank=True)
    definition = serializers.JSONField(required=False)


class SmartGroupSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    description = serializers.CharField()
    definition = serializers.JSONField()
    archived = serializers.BooleanField()
    created_at = serializers.DateTimeField()
    updated_at = serializers.DateTimeField()


class SmartQuestionOptionSerializer(serializers.Serializer):
    value = serializers.CharField(help_text="What a rule compares with.")
    label = serializers.CharField()


class SmartQuestionSerializer(serializers.Serializer):
    id = serializers.CharField(help_text="The `key` of an `answer` rule.")
    label = serializers.CharField()
    options = SmartQuestionOptionSerializer(many=True)


class SmartGroupPreviewSerializer(serializers.Serializer):
    count = serializers.IntegerField(help_text="Members that match and the caller may see.")
    membership_ids = serializers.ListField(child=serializers.IntegerField(), help_text="At most the first 50 ids.")
