from rest_framework import serializers


class GenericObjectSerializer(serializers.Serializer):
    detail = serializers.CharField(required=False)


class HealthSerializer(serializers.Serializer):
    status = serializers.CharField()


class ReadinessSerializer(serializers.Serializer):
    status = serializers.CharField()
    database = serializers.CharField()


class ReadinessFailureSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["unavailable"])
    code = serializers.ChoiceField(choices=["readiness_unavailable"])
    detail = serializers.CharField(required=False, help_text="Available to authenticated staff.")


class EmptySerializer(serializers.Serializer):
    pass


class ContainerProductSummarySerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    available_quantity = serializers.IntegerField()
    tracking_mode = serializers.CharField()


class ContainerAssetSummarySerializer(serializers.Serializer):
    id = serializers.IntegerField()
    asset_tag = serializers.CharField()
    product = serializers.CharField()
    status = serializers.CharField()
