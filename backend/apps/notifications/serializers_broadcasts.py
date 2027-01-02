from rest_framework import serializers

from apps.notifications.models_broadcasts import MemberBroadcast


class BroadcastSegmentSerializer(serializers.Serializer):
    plan_id = serializers.IntegerField(min_value=1, required=False)
    status = serializers.ChoiceField(choices=('active', 'lapsed'), required=False)
    machine_type_id = serializers.IntegerField(min_value=1, required=False)


class BroadcastInputSerializer(BroadcastSegmentSerializer):
    title = serializers.CharField(max_length=200)
    body = serializers.CharField(max_length=12000)


class BroadcastSerializer(serializers.ModelSerializer):
    class Meta:
        model = MemberBroadcast
        fields = ('id', 'title', 'body', 'created_at')
        read_only_fields = fields


class BroadcastResultSerializer(serializers.Serializer):
    broadcast = BroadcastSerializer()
    recipients = serializers.IntegerField()
    replayed = serializers.BooleanField()


class SegmentChoiceSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()


class BroadcastOptionsSerializer(serializers.Serializer):
    plans = SegmentChoiceSerializer(many=True)
    machine_types = SegmentChoiceSerializer(many=True)


class BroadcastRecipientPreviewSerializer(serializers.Serializer):
    recipients = serializers.IntegerField()
    limit = serializers.IntegerField()


class BroadcastHistoryRowSerializer(BroadcastSerializer):
    recipients = serializers.IntegerField(allow_null=True)

    class Meta(BroadcastSerializer.Meta):
        fields = (*BroadcastSerializer.Meta.fields, 'recipients')


class BroadcastHistoryPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = BroadcastHistoryRowSerializer(many=True)
