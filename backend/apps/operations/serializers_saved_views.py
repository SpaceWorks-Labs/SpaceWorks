from django.utils.translation import gettext
from rest_framework import serializers
import re

from apps.admin_api.staff_list_scope import ENTITY_ACTIONS
from apps.operations.models_saved_views import SavedView
from apps.core.input_bounds import MaxItemsValidator


class SavedViewSerializer(serializers.ModelSerializer):
    owner_username = serializers.CharField(source="owner.username", read_only=True)
    entity = serializers.ChoiceField(choices=list(ENTITY_ACTIONS))
    state = serializers.DictField(child=serializers.CharField(max_length=250, allow_blank=True), validators=[MaxItemsValidator(20)])  # validate_state refuses more than 20 keys

    class Meta:
        model = SavedView
        fields = ["id", "makerspace", "owner", "owner_username", "name", "entity", "state", "shared", "created_at", "updated_at"]
        read_only_fields = ["id", "makerspace", "owner", "created_at", "updated_at"]
        extra_kwargs = {"owner": {"allow_null": True}}  # null: staff of another unit, whom the reader may not know

    def validate_state(self, value):
        if len(value) > 20:
            raise serializers.ValidationError(gettext("At most 20 list-state keys are allowed."))
        # Values are filter snapshots, never navigation URLs or executable actions.
        allowed = {"id", "q", "search", "ordering", "page", "status", "subject_type", "due_state", "archived", "low_stock", "role", "state", "starts_at", "ends_at", "action", "actor", "targetType", "targetId", "start", "end", "history", "pendingPage", "acceptedPage", "activePage", "historyPage", "requestPage", "requestState", "requestOrdering"}
        allowed |= {"columns", "density", "out_of_stock", "queue"}
        allowed |= {"triage", "prize", "round", "below_target"}  # L21b staff event lists (X40)
        allowed |= {"event", "reply", "list", "collected"}  # parity E-B5: one event's guest list
        allowed |= {"machine", "member", "machine_type", "source", "since", "until"}  # open item A17: Machines list filters
        if set(value) - allowed:
            raise serializers.ValidationError(gettext("Unsupported list-state key."))
        if "density" in value and value["density"] not in {"comfortable", "compact"}:
            raise serializers.ValidationError(gettext("Unsupported table density."))
        columns = value.get("columns", "")
        if columns:
            keys = columns.split(",")
            if len(keys) > 30 or len(keys) != len(set(keys)) or any(
                not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]{0,79}", key) for key in keys
            ):
                raise serializers.ValidationError(gettext("Choose distinct column identifiers."))
        return value


class SavedViewListSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = SavedViewSerializer(many=True)
