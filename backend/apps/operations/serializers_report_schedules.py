from django.utils.translation import gettext
from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from apps.accounts import pii_presentation, rbac
from apps.accounts.concealed_fields import ConcealedPrimaryKeyRelatedField
from apps.core.input_bounds import MaxItemsValidator
from apps.operations import report_schedule_holders as holders
from apps.operations.report_schedule_reach import reach_matches
from apps.operations.report_schedule_rules import ReportConditionField, validate_condition, validate_roles

from apps.evidence.storage import StorageUnavailable
from apps.integrations.models_destinations import NotificationDestination
from apps.integrations.notification_enums import ChatNotificationChannel
from apps.makerspaces.local_time import to_local
from apps.makerspaces.member_unit_scope import require_space_wide
from apps.operations.models_report_schedules import (
    MAX_RECIPIENT_EMAILS,
    ReportDelivery,
    ReportSchedule,
)
from apps.operations.report_delivery_storage import signed_download_url
from apps.operations.report_registry import REPORT_KEYS, REPORT_REGISTRY
from apps.operations.serializers_report_views_filters import allowed_report_filters
from apps.payments.models import Payment
from apps.payments.payout_session import full_session, is_payout_report


class ReportScheduleFiltersSerializer(serializers.Serializer):
    """The subset of manual-export query parameters a schedule may pin.

    `window_days` is the recurring-report shape ("the last 7 days, every Monday"); fixed
    `start`/`end` reproduce the same file each run and are mutually exclusive with it.
    `period` is a calendar period, worked out on each run in the makerspace's time zone.
    """

    start = serializers.DateField(required=False)
    end = serializers.DateField(required=False)
    window_days = serializers.IntegerField(required=False, min_value=1, max_value=366)
    period = serializers.ChoiceField(choices=["previous_month"], required=False,
                                     help_text="previous_month: the whole calendar month before the run.")
    status = serializers.ChoiceField(choices=Payment.Status.choices, required=False)
    subject_type = serializers.ChoiceField(choices=Payment.SubjectType.choices, required=False)
    months = serializers.IntegerField(required=False, min_value=1, max_value=120)
    subject_kind = serializers.CharField(max_length=48, required=False)
    subject_id = serializers.IntegerField(min_value=1, required=False)

    def to_internal_value(self, data):
        # Nested serializers receive raw data here, before DRF drops unknown keys.
        if isinstance(data, dict) and set(data) - set(self.fields):
            raise serializers.ValidationError({"non_field_errors": [gettext("Unknown report filter.")]})
        return super().to_internal_value(data)

    def validate(self, attrs):
        from .report_subjects import SubjectFilterSerializer
        subject = SubjectFilterSerializer(data=attrs)
        subject.is_valid(raise_exception=True)
        if attrs.get("window_days") and (attrs.get("start") or attrs.get("end")):
            raise serializers.ValidationError(gettext("Use either window_days or start/end, not both."))
        if attrs.get("period") and any(attrs.get(key) for key in ("window_days", "start", "end")):
            raise serializers.ValidationError(gettext("Use period on its own, without window_days or start/end."))
        if attrs.get("start") and attrs.get("end") and attrs["start"] > attrs["end"]:
            raise serializers.ValidationError({"end": gettext("End date must be on or after start date.")})
        return attrs


@extend_schema_field(ReportScheduleFiltersSerializer)
class ReportScheduleFiltersField(serializers.JSONField):
    """Typed filter schema with JSON storage and nested boundary validation."""
    default_validators = [MaxItemsValidator(9)]  # ReportScheduleFiltersSerializer declares nine keys


class ReportDeliverySerializer(serializers.ModelSerializer):
    download_url = serializers.SerializerMethodField()
    download_withheld = serializers.SerializerMethodField(
        help_text="Why this reader gets no link although a file is kept: window_needed or built_with_other_access.")

    class Meta:
        model = ReportDelivery
        fields = ("id", "status", "error", "created_at", "expires_at", "download_url", "download_withheld")
        read_only_fields = fields

    @staticmethod
    def _kept(delivery):
        return bool(delivery.object_key) and not (delivery.expires_at and delivery.expires_at <= timezone.now())

    def get_download_withheld(self, delivery) -> str:
        request = self.context.get("request")
        if request is None or not self._kept(delivery):
            return ""
        definition = REPORT_REGISTRY.get(delivery.schedule.report_key)
        if holders.holds_names(definition) and not pii_presentation.pii_visible(
                request.user, delivery.schedule.makerspace_id):
            return "window_needed"
        return "" if reach_matches(request.user, delivery, definition) else "built_with_other_access"

    @extend_schema_field(serializers.URLField(allow_null=True))  # null: no file, or a reader who gets no link
    def get_download_url(self, delivery):
        if not self._kept(delivery):
            return None
        request = self.context.get("request")
        definition = REPORT_REGISTRY.get(delivery.schedule.report_key)
        if request is not None and definition is not None and is_payout_report(definition) and not full_session(request):
            return None  # 224(c): no presigned payout file for a token or OAuth client
        if self.get_download_withheld(delivery):
            return None
        try:
            made = to_local(delivery.schedule.makerspace, delivery.created_at)  # named after the space's own day
            return signed_download_url(delivery.object_key, made.date())
        except StorageUnavailable:
            return None


class ReportScheduleSerializer(serializers.ModelSerializer):
    report_key = serializers.ChoiceField(choices=[(key, key) for key in REPORT_KEYS])
    filters = ReportScheduleFiltersField(required=False)
    condition = ReportConditionField(required=False)
    recipient_roles = serializers.ListField(child=serializers.SlugField(max_length=80), required=False, max_length=20)
    recipient_actions = serializers.ListField(child=serializers.ChoiceField(choices=sorted(rbac.ROLE_GRANTABLE_ACTIONS)), required=False, max_length=20)
    next_run_at = serializers.DateTimeField(required=False)
    recipient_emails = serializers.ListField(
        child=serializers.EmailField(max_length=254), required=False, max_length=MAX_RECIPIENT_EMAILS,
    )
    destination = ConcealedPrimaryKeyRelatedField(
        queryset=NotificationDestination.objects.none(), required=False, allow_null=True,
    )
    last_delivery = serializers.SerializerMethodField()
    blocked_reason = serializers.SerializerMethodField(help_text="Why no run can happen; empty when runs can.")
    can_take_over = serializers.SerializerMethodField()
    holds_names = serializers.SerializerMethodField()
    take_over_drops = serializers.SerializerMethodField(
        help_text="Addresses a take-over always removes; only filled when the reader may take over.")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "request" in self.context and "makerspace" in self.context:
            # Scope before resolving a submitted ID, including the DRF field lookup.
            actor = self.context["request"].user
            destinations = NotificationDestination.objects.none()
            for action in {definition.required_action for definition in REPORT_REGISTRY.values()}:
                destinations = destinations | rbac.scope_by_action(actor, action, NotificationDestination.objects.all())
            self.fields["destination"].queryset = destinations.filter(makerspace=self.context["makerspace"])

    class Meta:
        model = ReportSchedule
        fields = (
            "id", "makerspace", "report_key", "filters", "grain", "format", "cadence",
            "next_run_at", "last_run_at", "is_active", "destination", "recipient_emails",
            "created_by", "created_at", "updated_at", "last_delivery",
            "condition", "recipient_roles", "recipient_actions", "blocked_reason", "can_take_over", "take_over_drops", "holds_names",
        )
        read_only_fields = ("id", "makerspace", "last_run_at", "created_by", "created_at", "updated_at")

    def get_blocked_reason(self, schedule) -> str:
        from apps.operations.report_schedule_services import _skip_reason
        return _skip_reason(schedule, REPORT_REGISTRY.get(schedule.report_key))

    def get_can_take_over(self, schedule) -> bool:
        request = self.context.get("request")
        definition = REPORT_REGISTRY.get(schedule.report_key)
        return bool(request and definition and holders.owner_reason(schedule, definition)
                    and holders.may_take_over(request.user, schedule, definition))

    def get_holds_names(self, schedule) -> bool:
        return holders.holds_names(REPORT_REGISTRY.get(schedule.report_key))

    def get_take_over_drops(self, schedule) -> list[str]:
        return sorted(holders.dropped_addresses(schedule)) if self.get_can_take_over(schedule) else []

    @extend_schema_field(ReportDeliverySerializer(allow_null=True))
    def get_last_delivery(self, schedule):
        delivery = schedule.deliveries.order_by("-created_at", "-id").first()
        return ReportDeliverySerializer(delivery, context=self.context).data if delivery else None

    def validate_filters(self, value):
        nested = ReportScheduleFiltersSerializer(data=value if value is not None else {})
        nested.is_valid(raise_exception=True)
        # Stored as JSON, so dates become ISO strings; the runner parses them back.
        return {
            key: item.isoformat() if hasattr(item, "isoformat") else item
            for key, item in nested.validated_data.items()
        }

    def validate_destination(self, destination):
        makerspace = self.context["makerspace"]
        if destination is None:
            return None
        # One message for both "not yours" and "not a room": no cross-tenant id probing.
        if destination.makerspace_id != makerspace.id or destination.channel not in ChatNotificationChannel.values:
            raise serializers.ValidationError(gettext("Unknown destination."))
        # Same refusal as creating a room on that channel: every run would only SKIP.
        from apps.integrations.dispatch_channels import channel_module_blocks

        if channel_module_blocks(makerspace, destination.channel):
            raise serializers.ValidationError(gettext('The {channel} module is not installed.').format(channel=destination.channel))
        if destination.pk != getattr(self.instance, "destination_id", None):
            # A room belongs to the whole space (decision 2297); e-mail, role and action recipients stay open.
            require_space_wide(self.context["request"].user, makerspace.id, rbac.Action.MANAGE_MAKERSPACE)
        return destination

    def validate_recipient_emails(self, emails):
        # Staff targets use live selectors. Explicit addresses are for external
        # recipients; legacy schedules are still reauthorized by the runner.
        from apps.makerspaces.models import MakerspaceMembership
        space = self.context["makerspace"]
        members = MakerspaceMembership.staff_tracks.none()
        for action in {definition.required_action for definition in REPORT_REGISTRY.values()}:
            members = members | rbac.scope_by_action(self.context["request"].user, action,
                                                     MakerspaceMembership.staff_tracks.all())
        known = {email.lower() for email in members.filter(makerspace=space).values_list("user__email", flat=True) if email}
        existing = {email.strip().lower() for email in getattr(self.instance, "recipient_emails", [])}
        if known & ({email.strip().lower() for email in emails} - existing):
            raise serializers.ValidationError(gettext("Use a recipient role or action for makerspace staff."))
        return emails

    def validate(self, attrs):
        current = self.instance
        report_key = attrs.get("report_key", getattr(current, "report_key", None))
        definition = REPORT_REGISTRY.get(report_key)
        if definition is not None and definition.platform_only:
            from .report_types import ReportNotFound
            raise ReportNotFound()
        if definition is None:
            raise serializers.ValidationError({"report_key": gettext("Report is unavailable on this deployment.")})
        from .report_retired import RETIRED_REPORT_KEYS
        if report_key in RETIRED_REPORT_KEYS and (current is None or current.report_key != report_key):
            # Decision 329: history only. A schedule that already exists keeps running; no new one.
            raise serializers.ValidationError({"report_key": gettext("This report is retired and cannot be newly scheduled.")})
        filters = attrs.get("filters", getattr(current, "filters", {}))
        from .report_subjects import reject_aggregate
        reject_aggregate(filters)
        from datetime import date
        from .report_request_contract import validate_report_dates
        validate_report_dates(
            date.fromisoformat(filters["start"]) if filters.get("start") else None,
            date.fromisoformat(filters["end"]) if filters.get("end") else None,
            report_key,
        )
        if set(filters) - (allowed_report_filters(report_key) | {"window_days", "period"}):
            raise serializers.ValidationError({"filters": gettext("Unsupported filters for this report.")})
        condition = attrs.get("condition", getattr(current, "condition", {}))
        try:
            validated = validate_condition(condition, definition)
        except serializers.ValidationError as exc:
            raise serializers.ValidationError({"condition": exc.detail}) from exc
        if "condition" in attrs:
            attrs["condition"] = validated
        roles = attrs.get("recipient_roles", getattr(current, "recipient_roles", []))
        if roles:
            try:
                validate_roles(self.context["request"].user, self.context["makerspace"], roles, definition.required_action)
            except serializers.ValidationError as exc:
                raise serializers.ValidationError({"recipient_roles": exc.detail}) from exc
        if not definition.exportable:
            raise serializers.ValidationError({"report_key": gettext("Report is not exportable.")})
        # The manual export refuses a report whose source module is off; a schedule for it
        # could only ever skip, so it is refused with the same 400 naming the module.
        from .report_sources import require_source

        for module in definition.required_modules:
            require_source(self.context["makerspace"], module)
        if not definition.schedulable:
            # Email/chat delivery would broaden custody of this report's data.
            raise serializers.ValidationError({"report_key": gettext("Report cannot be scheduled.")})
        fmt = attrs.get("format", getattr(current, "format", "csv"))
        if fmt not in definition.allowed_formats:
            raise serializers.ValidationError({"format": gettext("Format not allowed for this report.")})
        grain = attrs.get("grain", getattr(current, "grain", (definition.grains or ("day",))[0]))
        if current is None and "grain" not in attrs:
            attrs["grain"] = grain
        allowed = definition.grains or ("day",)
        if grain not in allowed:
            raise serializers.ValidationError({"grain": gettext('Use one of: {value}.').format(value=', '.join(allowed))})
        destination = attrs.get("destination", getattr(current, "destination", None))
        emails = attrs.get("recipient_emails", getattr(current, "recipient_emails", None) or [])
        actions = attrs.get("recipient_actions", getattr(current, "recipient_actions", []))
        if destination is None and not emails and not roles and not actions:
            raise serializers.ValidationError(
                {"recipient_emails": gettext("Choose a destination, email, role or action recipient.")}
            )
        if current is None and not attrs.get("next_run_at"):
            attrs["next_run_at"] = timezone.now()
        return attrs
