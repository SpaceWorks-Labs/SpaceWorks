from rest_framework import serializers

from apps.admin_api.serializers_member_email import MemberEmailField
from apps.makerspaces.models import Makerspace
from apps.makerspaces.platform import available_modules
from apps.separability.tombstones import unavailable_apps


class StaffLimitedField(serializers.BooleanField):
    """True when the reader's staff role here is limited to a unit or to grouping values (decision 2251).

    The console reads it to leave out whole-space screens; it works with units switched off, where the
    unit list (and its own `scoped`) is not served.
    """

    def __init__(self, **kwargs):
        super().__init__(read_only=True, source="*", **kwargs)

    def to_representation(self, space):
        from apps.accounts import rbac
        from apps.groupings.models import StaffGroupingScope
        from apps.makerspaces.member_unit_scope import is_narrowed
        from apps.makerspaces.models_member_units import StaffUnitScope

        request = self.context.get("request")
        if request is None or not request.user.is_authenticated:
            return False
        limited = self.context.get("staff_limit_spaces")
        if limited is None:  # two queries for a whole list; only spaces with a limit row are then checked
            limited = self.context["staff_limit_spaces"] = {
                pk for model in (StaffUnitScope, StaffGroupingScope)
                for pk in model.objects.filter(membership__user=request.user).values_list("makerspace_id", flat=True)}
        return space.pk in limited and is_narrowed(request.user, space.pk, rbac.Action.MANAGE_MAKERSPACE)


class MakerspaceSwitcherSerializer(serializers.ModelSerializer):
    """Minimal makerspace row for the staff console switcher."""

    enabled_modules = serializers.SerializerMethodField()
    unavailable_apps = serializers.SerializerMethodField()
    staff_limited = StaffLimitedField()
    member_email = MemberEmailField()

    def get_enabled_modules(self, obj) -> list[str]:
        # The console turns these keys straight into tabs, so it must be told what
        # this deployment actually serves. A tombstoned app's key stays stored on the
        # row -- uninstall retains data -- but shipping it here would render a tab
        # whose every request 404s.
        return available_modules(obj)

    def get_unavailable_apps(self, obj) -> list[str]:
        # Covers the tabs `enabled_modules` cannot: `warranty` is gated by core
        # `staff_admin` and owns no module key, so tombstoning it drops no key and
        # the tab would survive. Empty on every deployment that tombstones nothing.
        return unavailable_apps()

    class Meta:
        model = Makerspace
        fields = [
            "id",
            "name",
            "public_code",
            "slug",
            "telegram_group_chat_id",
            # Module flags are frontend-safe (already in the public bootstrap) and are
            # required so the console can gate module tabs (Machines, Events, ...) for a
            # switcher-slim role such as machine_manager / print_manager.
            "enabled_modules",
            "enabled_features",
            "unavailable_apps", "staff_limited", "member_email",
            # Public: the bootstrap already serves it. Area consoles gate their #205 public-stats
            # editors on it, and area managers without VIEW_INVENTORY receive only this slim row.
            "public_site_enabled",
        ]
        read_only_fields = fields


from apps.admin_api.serializers_loan_policy import ReturnPolicySerializer  # noqa: E402,F401
