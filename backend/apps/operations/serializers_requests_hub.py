"""Typed shape of the Requests hub (DEEP-UX-5), for the OpenAPI schema."""

from rest_framework import serializers

from apps.operations.serializers_attention import AttentionLinkSerializer


class HubPersonSerializer(serializers.Serializer):
    id = serializers.IntegerField(allow_null=True)  # null: staff of another unit, whom the reader may not know
    name = serializers.CharField()


class HubRowSerializer(serializers.Serializer):
    type = serializers.CharField(help_text="Type key; see `types`.")
    area = serializers.CharField(help_text="Console area: lending, people, events, bookings, machines, money...")
    id = serializers.CharField(help_text="Primary key of the domain record as text (an integer, or a UUID for event "
                                         "payouts); unique per type, not across types.")
    title = serializers.CharField(allow_blank=True, help_text="Domain text (item, event, room...); blank means "
                                                                 "the client shows the type name.")
    subtitle = serializers.CharField(allow_blank=True)
    status = serializers.CharField(help_text="The domain record's own status value.")
    created_at = serializers.DateTimeField()
    due_at = serializers.CharField(allow_null=True, help_text="ISO datetime, or ISO date for day-granular deadlines.")
    overdue = serializers.BooleanField()
    requester = HubPersonSerializer(allow_null=True)
    assignee = HubPersonSerializer(allow_null=True)
    link = AttentionLinkSerializer(help_text="Console tab + filters of the domain page that owns the record.")
    version = serializers.IntegerField(allow_null=True, help_text="Event registrations: send it as `versions` "
                                       "when approving, so an entry that changed since is refused (`stale_version`). "
                                       "Null for every other type.")
    has_answers = serializers.BooleanField(help_text="The person filled in a form; read it on the page `link` opens.")
    quick_actions = serializers.ListField(child=serializers.CharField(),
                                          help_text="Decisions the type's bulk route accepts for this row.")


class HubTypeSerializer(serializers.Serializer):
    key = serializers.CharField()
    area = serializers.CharField()
    pending = serializers.IntegerField(help_text="Waiting rows, ignoring the request's filters.")
    matching = serializers.IntegerField(help_text="Waiting rows matching every filter except `type`.")
    statuses = serializers.ListField(child=serializers.CharField())
    has_assignee = serializers.BooleanField()
    has_due = serializers.BooleanField()


class RequestsHubSerializer(serializers.Serializer):
    class Meta:
        ref_name = "RequestsHub"

    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    page = serializers.IntegerField()
    page_size = serializers.IntegerField()
    results = HubRowSerializer(many=True)
    types = HubTypeSerializer(many=True, help_text="Every type this caller may see here, even with zero rows.")
    total = serializers.IntegerField(help_text="Sum of `pending`: the nav badge.")
    errors = serializers.ListField(child=serializers.CharField(), help_text="Types whose rows failed to load.")
