"""The only anonymous profile projection. Explicit fields prevent accidental PII leaks."""

from rest_framework import serializers
from .public_profile_validation import SkillSerializer, HttpsLinkSerializer
from .showcase_serializers import ProjectLinkReadSerializer


class PublicGalleryImageSerializer(serializers.Serializer):
    image_url = serializers.CharField()
    caption = serializers.CharField()


class PublicPersonSerializer(serializers.Serializer):
    display_name = serializers.CharField()
    handle = serializers.CharField()
    avatar_url = serializers.CharField(allow_null=True)


class PublicTimelineSerializer(serializers.Serializer):
    kind = serializers.CharField()
    title = serializers.CharField()
    organization = serializers.CharField()
    location = serializers.CharField()
    start = serializers.DateField()
    end = serializers.DateField(allow_null=True)
    description = serializers.CharField()
    order = serializers.IntegerField()


class PublicProjectSerializer(serializers.Serializer):
    title = serializers.CharField()
    subtitle = serializers.CharField()
    description = serializers.CharField()
    tags = serializers.ListField(child=serializers.CharField())
    image_url = serializers.CharField(allow_null=True)
    links = ProjectLinkReadSerializer(many=True)
    status = serializers.CharField(required=False)
    started_on = serializers.DateField(required=False, allow_null=True)
    finished_on = serializers.DateField(required=False, allow_null=True)
    gallery = PublicGalleryImageSerializer(many=True, required=False)
    owner = PublicPersonSerializer(required=False, allow_null=True)
    teammates = PublicPersonSerializer(many=True, required=False)


class PublicVouchSerializer(serializers.Serializer):
    handle = serializers.CharField()
    display_name = serializers.CharField()


class PublicProfileSerializer(serializers.Serializer):
    viewer_is_owner = serializers.BooleanField()
    handle = serializers.CharField()
    display_name = serializers.CharField()
    avatar_url = serializers.CharField(allow_null=True)
    verified = serializers.BooleanField()
    headline = serializers.CharField()
    institution = serializers.CharField()
    bio = serializers.CharField()
    domains = serializers.ListField(child=serializers.CharField())
    skills = SkillSerializer(many=True)
    links = HttpsLinkSerializer(many=True)
    timeline = PublicTimelineSerializer(many=True)
    projects = PublicProjectSerializer(many=True)
    vouched_by = PublicVouchSerializer(many=True)
    vouched_count = serializers.IntegerField()
    show_activity_graph = serializers.BooleanField()
    show_events = serializers.BooleanField()
    show_speaking = serializers.BooleanField()
    show_projects = serializers.BooleanField()
    show_machine_activity = serializers.BooleanField()
    show_bookings = serializers.BooleanField()
    show_loans = serializers.BooleanField()


class PublicEventSerializer(serializers.Serializer):
    title = serializers.CharField()
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField()
    badge = serializers.ChoiceField(choices=["ATTENDED", "HOSTED", "SPOKE"])
    host = serializers.CharField()
    # The event's own zone, so the profile shows the event's calendar day, not the viewer's (line-web-04a).
    timezone_name = serializers.CharField(required=False)


class DailyBucketSerializer(serializers.Serializer):
    date = serializers.DateField()
    count = serializers.IntegerField()
    families = serializers.DictField(child=serializers.IntegerField())


class PublicActivitySerializer(serializers.Serializer):
    from_ = serializers.DateField(source="from")
    to = serializers.DateField()
    timezone = serializers.CharField()
    days = DailyBucketSerializer(many=True)

    def get_fields(self):
        fields = super().get_fields()
        fields["from"] = fields.pop("from_")
        fields["from"].source = None
        return fields


class PublicProjectPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = PublicProjectSerializer(many=True)


class PublicEventPageSerializer(PublicProjectPageSerializer):
    results = PublicEventSerializer(many=True)


class PublicMembershipSerializer(serializers.Serializer):
    slug = serializers.CharField()
    name = serializers.CharField()
    role_title = serializers.CharField(allow_null=True)
    started_on = serializers.DateField()


class PublicAccountCardSerializer(serializers.Serializer):
    """Optional fields are absent on the minimal card, rather than empty hints."""

    display_name = serializers.CharField()
    avatar_url = serializers.CharField(allow_null=True)
    handle = serializers.CharField(required=False)
    bio = serializers.CharField(required=False, allow_blank=True)
    projects = PublicProjectSerializer(many=True, required=False)
    memberships = PublicMembershipSerializer(many=True, required=False)
