"""Request and response shapes of the project and skills-directory API (decisions 978-982)."""

from django.utils.translation import gettext
from rest_framework import serializers

from .models_account_profile import PROJECT_STATUS_KEYS
from .showcase_projects import clean_link

MAX_TITLE, MAX_DESCRIPTION, MAX_TAGS, MAX_TAG = 200, 10000, 10, 30


class ShowcaseProjectLinkSerializer(serializers.Serializer):
    label = serializers.CharField(max_length=60, trim_whitespace=True)
    url = serializers.CharField(max_length=500)

    def validate_url(self, value):
        url = clean_link(value)
        if url is None:
            raise serializers.ValidationError(gettext("Use an http or https link without credentials."))
        return url


class ShowcaseProjectWriteSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=MAX_TITLE, trim_whitespace=True)
    subtitle = serializers.CharField(max_length=200, required=False, allow_blank=True)
    description = serializers.CharField(max_length=MAX_DESCRIPTION, required=False, allow_blank=True,
                                        help_text="Markdown. Stored as typed and rendered safely by clients.")
    tags = serializers.ListField(child=serializers.CharField(max_length=MAX_TAG, allow_blank=False),
                                 max_length=MAX_TAGS, required=False)
    links = ShowcaseProjectLinkSerializer(many=True, max_length=10, required=False)
    status = serializers.ChoiceField(choices=PROJECT_STATUS_KEYS, required=False)
    started_on = serializers.DateField(required=False, allow_null=True)
    finished_on = serializers.DateField(required=False, allow_null=True)
    public_visible = serializers.BooleanField(required=False, help_text="Published (true) or a draft (false).")

    def validate_tags(self, value):
        seen, tags = set(), []
        for tag in value:
            tag = tag.strip()
            if tag and tag.casefold() not in seen:
                seen.add(tag.casefold())
                tags.append(tag)
        return tags

    def validate(self, attrs):
        started = attrs.get("started_on", getattr(self.instance, "started_on", None))
        finished = attrs.get("finished_on", getattr(self.instance, "finished_on", None))
        if started and finished and finished < started:
            raise serializers.ValidationError({"finished_on": gettext("The end date cannot be before the start.")})
        return attrs


class ProjectPersonSerializer(serializers.Serializer):
    account_id = serializers.IntegerField(required=False)
    display_name = serializers.CharField()
    handle = serializers.CharField(allow_null=True)
    avatar_url = serializers.CharField(allow_null=True)


class ProjectGalleryImageSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    image_url = serializers.CharField()
    caption = serializers.CharField()


class ProjectLinkReadSerializer(serializers.Serializer):
    label = serializers.CharField()
    url = serializers.CharField()


class ShowcaseProjectSerializer(serializers.Serializer):
    id = serializers.IntegerField(required=False)
    title = serializers.CharField()
    subtitle = serializers.CharField()
    description = serializers.CharField()
    tags = serializers.ListField(child=serializers.CharField())
    links = ProjectLinkReadSerializer(many=True)
    public_visible = serializers.BooleanField()
    status = serializers.CharField()
    started_on = serializers.DateField(allow_null=True)
    finished_on = serializers.DateField(allow_null=True)
    image_url = serializers.CharField(allow_null=True, help_text="The banner image.")
    imported = serializers.BooleanField()
    gallery = ProjectGalleryImageSerializer(many=True)
    owner = ProjectPersonSerializer(allow_null=True)
    teammates = ProjectPersonSerializer(many=True)
    updated_at = serializers.DateTimeField()
    is_owner = serializers.BooleanField(required=False)
    hidden = serializers.BooleanField(required=False, help_text="Staff list only.")
    hide_id = serializers.IntegerField(required=False, allow_null=True, help_text="Staff list only.")


class ShowcaseProjectPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = ShowcaseProjectSerializer(many=True)


class TeammateAddSerializer(serializers.Serializer):
    account_id = serializers.IntegerField(required=False, min_value=1, max_value=9223372036854775807)
    handle = serializers.CharField(required=False, max_length=30)

    def validate(self, attrs):
        if bool(attrs.get("account_id")) == bool(attrs.get("handle")):
            raise serializers.ValidationError(gettext("Send either account_id or handle."))
        return attrs


class PersonSearchSerializer(serializers.Serializer):
    results = ProjectPersonSerializer(many=True)


class ShowcaseImageAttachSerializer(serializers.Serializer):
    object_key = serializers.CharField(max_length=500)
    caption = serializers.CharField(max_length=200, required=False, allow_blank=True)


class SkillEntrySerializer(serializers.Serializer):
    name = serializers.CharField()
    level = serializers.IntegerField(help_text="1 learning, 2 proficient, 3 can teach.")
    key = serializers.CharField(required=False)
    hidden = serializers.BooleanField(required=False, help_text="Staff lists only; members never see hidden entries.")
    hide_id = serializers.IntegerField(required=False, allow_null=True, help_text="Staff lists only: the hide to delete.")


class DirectoryMemberSerializer(serializers.Serializer):
    membership_id = serializers.IntegerField()
    display_name = serializers.CharField()
    handle = serializers.CharField(allow_null=True)
    avatar_url = serializers.CharField(allow_null=True)
    skills = SkillEntrySerializer(many=True)


class SkillFacetSerializer(serializers.Serializer):
    name = serializers.CharField()
    key = serializers.CharField()
    members = serializers.IntegerField()
    can_teach = serializers.IntegerField()


class SkillDirectorySerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = DirectoryMemberSerializer(many=True)
    facets = SkillFacetSerializer(many=True)


class SkillSuggestionsSerializer(serializers.Serializer):
    results = serializers.ListField(child=serializers.CharField())


class ShowcaseHideRequestSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=("skill", "project"))
    membership_id = serializers.IntegerField(required=False, min_value=1)
    skill_key = serializers.CharField(required=False, max_length=60)
    project_id = serializers.IntegerField(required=False, min_value=1)
    reason = serializers.CharField(required=False, max_length=300, allow_blank=True)

    def validate(self, attrs):
        if attrs["kind"] == "skill" and not (attrs.get("membership_id") and attrs.get("skill_key")):
            raise serializers.ValidationError(gettext("A skill needs membership_id and skill_key."))
        if attrs["kind"] == "project" and not attrs.get("project_id"):
            raise serializers.ValidationError(gettext("A project needs project_id."))
        return attrs


class ShowcaseHideSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    kind = serializers.CharField()
    membership_id = serializers.IntegerField(allow_null=True)
    skill_key = serializers.CharField()
    project_id = serializers.IntegerField(allow_null=True)
    reason = serializers.CharField()
    created_at = serializers.DateTimeField()
