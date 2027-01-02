from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from apps.payments.money_fields import MoneyField
from django.utils import timezone

from apps.events.capacity import (
    availability_label,
    effective_registration_cutoff,
    registration_is_open,
)
from apps.events.models import Event, EventCollaborator, EventRegistration
from apps.events.serializers_public import (
    EventOrganizerSummarySerializer,
    PublicEventRegistrationInputSerializer,
    PublicEventSerializer,
)
from apps.forms_schema.openapi import versioned_form_schema
from apps.inventory import public_image_storage
from apps.makerspaces.models import MakerspaceWaiver


class EventCollaboratorReplaceSerializer(serializers.Serializer):
    slugs = serializers.ListField(
        child=serializers.SlugField(max_length=50),
        allow_empty=True, max_length=100,
    )
    # line-web-04 P5-F11: the partner slugs the caller last saw. When sent, a set that changed since
    # is refused with 409 `stale_collaborators` instead of silently dropping a partner added meanwhile.
    expected_slugs = serializers.ListField(
        child=serializers.SlugField(max_length=50),
        allow_empty=True, max_length=100, required=False,
        help_text="Optional. The current partner slugs as the caller saw them; a mismatch answers 409 stale_collaborators.",
    )


class EventCollaborationRespondSerializer(serializers.Serializer):
    accept = serializers.BooleanField()


class CollaborativeEventRegistrationInputSerializer(
    PublicEventRegistrationInputSerializer,
):
    host_waiver_id = serializers.IntegerField(
        min_value=1, required=False, allow_null=True,
    )
    host_waiver_version = serializers.CharField(
        max_length=64, required=False, allow_null=True,
    )
    # The affirmative act, required at the API boundary rather than assumed from the
    # presence of an id. A checkbox in one client is not evidence: without this field any
    # authenticated caller could echo back the visible id and version and the backend would
    # persist and audit an "acceptance" that nobody ever made -- which is worse than storing
    # nothing, because it manufactures evidence about a real person's agreement.
    host_waiver_accepted = serializers.BooleanField(required=False, default=False)


class HostWaiverSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    version = serializers.CharField(read_only=True)
    body = serializers.CharField(read_only=True)


class EventCollaboratorSerializer(serializers.ModelSerializer):
    event_id = serializers.IntegerField(read_only=True)
    makerspace_id = serializers.IntegerField(read_only=True)
    makerspace_name = serializers.CharField(source="makerspace.name", read_only=True)
    makerspace_slug = serializers.SlugField(source="makerspace.slug", read_only=True)
    invited_by_id = serializers.IntegerField(allow_null=True, read_only=True)
    responded_by_id = serializers.IntegerField(allow_null=True, read_only=True)

    class Meta:
        model = EventCollaborator
        fields = (
            "id", "event_id", "makerspace_id", "makerspace_name",
            "makerspace_slug", "status", "invited_by_id", "responded_by_id",
            "created_at", "responded_at",
        )
        read_only_fields = fields


class EventCollaborationInboxSerializer(serializers.ModelSerializer):
    event_id = serializers.IntegerField(read_only=True)
    event_title = serializers.CharField(source="event.title", read_only=True)
    starts_at = serializers.DateTimeField(source="event.starts_at", read_only=True)
    ends_at = serializers.DateTimeField(source="event.ends_at", read_only=True)
    timezone_name = serializers.CharField(source="event.timezone_name", read_only=True)
    host_name = serializers.CharField(source="event.makerspace.name", read_only=True)
    host_slug = serializers.SlugField(source="event.makerspace.slug", read_only=True)

    class Meta:
        model = EventCollaborator
        fields = (
            "id", "event_id", "event_title", "starts_at", "ends_at", "timezone_name",
            "host_name", "host_slug", "status", "created_at", "responded_at",
        )
        read_only_fields = fields


from .serializers_ticketing_public import EventTicketingPublicSerializer


from .serializers_organization_audience import OrganizationAudienceFields


class CollaborativeEventSerializer(OrganizationAudienceFields, EventTicketingPublicSerializer):
    show_registration_count = serializers.BooleanField(read_only=True)
    registration_count = serializers.SerializerMethodField()
    get_registration_count = PublicEventSerializer.get_registration_count
    payment_amount = MoneyField(max_digits=13, decimal_places=3, read_only=True)
    currency = serializers.SerializerMethodField()
    get_currency = PublicEventSerializer.get_currency
    id = serializers.IntegerField(read_only=True)
    title = serializers.CharField(read_only=True)
    description = serializers.CharField(read_only=True)
    starts_at = serializers.DateTimeField(read_only=True)
    ends_at = serializers.DateTimeField(read_only=True)
    timezone_name = serializers.CharField(read_only=True, help_text="The event's own clock, on which its times are shown.")
    location = serializers.CharField(read_only=True)
    location_kind = serializers.ChoiceField(
        choices=Event.LocationKind.choices,
        read_only=True,
    )
    custom_form = serializers.SerializerMethodField()
    capacity = serializers.IntegerField(min_value=0, read_only=True)
    availability = serializers.SerializerMethodField()
    registration_requires_approval = serializers.BooleanField(read_only=True)
    effective_registration_cutoff_at = serializers.SerializerMethodField()
    registration_open = serializers.SerializerMethodField()
    image_url = serializers.SerializerMethodField()
    host_name = serializers.CharField(source="makerspace.name", read_only=True)
    host_slug = serializers.SlugField(source="makerspace.slug", read_only=True)
    host_waiver = serializers.SerializerMethodField()
    consent_repair_required = serializers.SerializerMethodField()
    my_registration_status = serializers.SerializerMethodField()
    organizers = EventOrganizerSummarySerializer(many=True, read_only=True)
    series = serializers.SerializerMethodField()

    @extend_schema_field(serializers.ChoiceField(choices=EventRegistration.Status.choices, allow_null=True))
    def get_my_registration_status(self, obj):
        return self.context.get("my_registration_statuses", {}).get(obj.pk)

    @extend_schema_field(versioned_form_schema())
    def get_custom_form(self, obj):
        # A version 2 form also names the event date, which its age question needs.
        from .hackathons.api_context import form_descriptor
        return form_descriptor(obj, obj.custom_form)

    @extend_schema_field(serializers.BooleanField())
    def get_consent_repair_required(self, obj):
        return obj.pk in self.context.get("consent_repair_event_ids", set())

    @extend_schema_field(
        {"type": "string", "enum": ["Available", "Limited", "Full"]}
    )
    def get_availability(self, obj):
        return availability_label(obj)

    @extend_schema_field(serializers.DateTimeField(allow_null=True))
    def get_effective_registration_cutoff_at(self, obj):
        return effective_registration_cutoff(obj)

    @extend_schema_field(serializers.BooleanField())
    def get_registration_open(self, obj):
        return registration_is_open(obj, timezone.now())

    @extend_schema_field(serializers.URLField(allow_null=True))
    def get_image_url(self, obj):
        key = obj.image_key
        if obj.series_id and "image_key" not in (obj.series_override_fields or []):
            key = obj.series.image_key
        return public_image_storage.public_url(key) or None

    @extend_schema_field({'type': 'object', 'nullable': True})
    def get_series(self, obj):
        if not obj.series_id:
            return None
        return {'public_token': obj.series.public_token, 'title': obj.series.title}

    @extend_schema_field(HostWaiverSerializer(allow_null=True))
    def get_host_waiver(self, obj):
        # Read from a context map built once by the view. Querying per row cost one query
        # per event -- and repeated identical queries whenever several events share a host --
        # on an unpaginated list. Falls back to a direct read so the serializer still works
        # when used on a single object without the context.
        waivers = self.context.get("active_host_waivers")
        if waivers is None:
            waiver = MakerspaceWaiver.objects.filter(
                makerspace=obj.makerspace, is_active=True,
            ).first()
        else:
            waiver = waivers.get(obj.makerspace_id)
        return HostWaiverSerializer(waiver).data if waiver else None
