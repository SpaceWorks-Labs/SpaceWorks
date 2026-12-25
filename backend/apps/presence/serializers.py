from django.utils.translation import gettext
from math import isfinite

from rest_framework import serializers
from django.utils import timezone
from drf_spectacular.utils import extend_schema_field

from apps.makerspaces.account_profile import display_name_for_user

from .models import PresenceSession
from .privacy import screen_privacy, settings_for


class StrictSerializer(serializers.Serializer):
    def to_internal_value(self, data):
        if hasattr(data, "keys"):
            unknown = set(data.keys()) - set(self.fields)
            if unknown:
                raise serializers.ValidationError({key: "Unknown field." for key in unknown})
        return super().to_internal_value(data)


class PresenceRenewSerializer(StrictSerializer):
    duration_minutes = serializers.IntegerField(min_value=15, max_value=480)


class SaidOnlyBooleanField(serializers.BooleanField):
    """Absent means "not said". Stock DRF reads a missing form-encoded checkbox as False, which un-hid the person."""

    default_empty_html = serializers.empty


class PresenceStartSerializer(PresenceRenewSerializer):
    status = serializers.ChoiceField(choices=["working", "visiting", "guest"], required=False)
    project_id = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    hide_on_display = SaidOnlyBooleanField(
        required=False, help_text="Send only a choice the person made; without it the saved choice stays.")
    latitude = serializers.FloatField(required=False, min_value=-90, max_value=90)
    longitude = serializers.FloatField(required=False, min_value=-180, max_value=180)
    accuracy = serializers.FloatField(required=False, min_value=0)

    def validate(self, attrs):
        for key in ("latitude", "longitude", "accuracy"):
            if key in attrs and not isfinite(attrs[key]):
                raise serializers.ValidationError({key: gettext("Provide a finite number.")})
        return attrs


class StaffPresenceStartSerializer(PresenceStartSerializer):
    account_id = serializers.IntegerField(min_value=1)
    # Decision 223 (j): staff witnessed the guest accept the waiver; stamped on their pass, audited.
    waiver_accepted_at_desk = serializers.BooleanField(required=False, default=False)
    pass_code = serializers.CharField(required=False, allow_blank=True, default="", max_length=200, help_text=(
        "The code on the guest's pass. Needed for a guest a member invited who has not taken part here yet."))


class StaffPresenceEndSerializer(StrictSerializer):
    account_id = serializers.IntegerField(min_value=1)


class PresencePrivacySerializer(StrictSerializer):
    show_names = serializers.BooleanField()
    allow_personal_opt_out = serializers.BooleanField()


class PresencePreferenceSerializer(StrictSerializer):
    hide_on_display = serializers.BooleanField()


class PresenceSessionSerializer(serializers.ModelSerializer):
    active = serializers.SerializerMethodField()
    names_displayed = serializers.SerializerMethodField()
    personal_opt_out_allowed = serializers.SerializerMethodField()
    project_id = serializers.IntegerField(source="account_project_id", read_only=True, allow_null=True)

    class Meta:
        model = PresenceSession
        fields = ["started_at", "expires_at", "ended_at", "end_reason", "active", "status",
                  "project_id", "hide_on_display", "names_displayed", "personal_opt_out_allowed"]

    @extend_schema_field(serializers.BooleanField)
    def get_active(self, obj):
        return obj.ended_at is None and obj.expires_at > timezone.now()

    @extend_schema_field(serializers.BooleanField)
    def get_names_displayed(self, obj):
        policy = self._display_policy(obj)
        return policy.show_names and not (policy.allow_personal_opt_out and obj.hide_on_display)

    @extend_schema_field(serializers.BooleanField)
    def get_personal_opt_out_allowed(self, obj):
        return self._display_policy(obj).allow_personal_opt_out

    def _display_policy(self, obj):
        if not hasattr(self, "_policies"):
            self._policies = {}
        if obj.makerspace_id not in self._policies:
            self._policies[obj.makerspace_id] = settings_for(obj.makerspace)
        return self._policies[obj.makerspace_id]


class PersonalPresenceSessionSerializer(PresenceSessionSerializer):
    def get_names_displayed(self, obj) -> bool:
        hidden = self.context.get("hidden_from_screens")
        if hidden is None:
            hidden = screen_privacy(obj.account, obj.makerspace)
        return not hidden and super().get_names_displayed(obj)


class PresenceCurrentSerializer(serializers.Serializer):
    active = serializers.BooleanField()
    session = PersonalPresenceSessionSerializer(allow_null=True)
    renewable = PersonalPresenceSessionSerializer(allow_null=True, required=False)
    presets = serializers.ListField(child=serializers.IntegerField(), required=False)
    personal_opt_out_allowed = serializers.BooleanField()
    names_displayed = serializers.BooleanField()
    hidden_from_screens = serializers.BooleanField(required=False)


class PresenceRosterSerializer(PresenceSessionSerializer):
    display_name = serializers.CharField(source="account.display_name")
    account_id = serializers.IntegerField(read_only=True)
    role_label = serializers.SerializerMethodField()

    class Meta(PresenceSessionSerializer.Meta):
        fields = [*PresenceSessionSerializer.Meta.fields, "account_id", "display_name", "role_label"]

    def to_representation(self, obj):
        # A username-only account still gets a name staff can act on (the guest lookup uses the same rule).
        data = super().to_representation(obj)
        data["display_name"] = display_name_for_user(obj.account)
        return data

    @extend_schema_field(serializers.CharField)
    def get_role_label(self, obj):
        if obj.membership_id is None:
            return "Guest"
        role = obj.membership.assigned_role
        return role.name if role else obj.membership.get_role_display()


class PresenceRosterPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = PresenceRosterSerializer(many=True)
    personal_opt_out_allowed = serializers.BooleanField()
    names_displayed = serializers.BooleanField()


class PresenceProjectSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    title = serializers.CharField()
    public_visible = serializers.BooleanField()


class PresenceProjectPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = PresenceProjectSerializer(many=True)


class PresenceTVRowSerializer(serializers.Serializer):
    display_name = serializers.CharField()
    status = serializers.ChoiceField(choices=PresenceSession.Status.choices)
    project_title = serializers.CharField(required=False)
    event_title = serializers.CharField(required=False)
    since = serializers.DateTimeField()
