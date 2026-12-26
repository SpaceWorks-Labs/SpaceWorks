"""What the bulk decisions accept: up to 50 unique ids, and what one kind of decision needs beside them."""
from django.utils.translation import gettext
from rest_framework import serializers

from apps.core.input_bounds import MaxItemsValidator

MAX_IDS = 50


class BulkIds(serializers.Serializer):
    ids = serializers.ListField(child=serializers.IntegerField(min_value=1), allow_empty=False, max_length=MAX_IDS)
    reason = serializers.CharField(required=False, allow_blank=True, max_length=500, default="")

    def validate_ids(self, value):
        if len(value) != len(set(value)):
            raise serializers.ValidationError(gettext("Ids must be unique."))
        return value


class RefundBulkIds(BulkIds):
    keep_membership = serializers.BooleanField(required=False)


class RegistrationBulkIds(BulkIds):
    versions = serializers.DictField(
        child=serializers.IntegerField(min_value=1), required=False, validators=[MaxItemsValidator(MAX_IDS)],
        help_text="The `version` of each registration as the caller saw it, by id. When approving, one that changed "
                  "since then refuses the batch with the cause `stale_version`.")
