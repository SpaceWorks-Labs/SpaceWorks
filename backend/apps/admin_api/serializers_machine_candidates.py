from rest_framework import serializers

from apps.accounts.models import User


class OperatorCandidateSerializer(serializers.ModelSerializer):
    user_id = serializers.IntegerField(source='pk', read_only=True)
    username = serializers.CharField(read_only=True)
    display_name = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ['user_id', 'username', 'display_name']
        read_only_fields = fields

    def get_display_name(self, obj) -> str:
        return obj.get_full_name() or obj.username
