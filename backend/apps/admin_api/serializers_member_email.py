"""Whether e-mail to members is off per message family, and the settings page that switches it (decision 2448)."""
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.accounts import rbac
from apps.integrations.models import NotificationPreference
from apps.integrations.models_endpoints import ChannelConfiguration
from apps.integrations.notification_catalog import default_state
from apps.makerspaces.platform import module_enabled

FAMILIES = ("members", "events")  # the families whose member mails staff switch on


class MemberEmailSerializer(serializers.Serializer):
    members = serializers.CharField(allow_null=True, help_text="Settings section that switches it on; null when on.")
    events = serializers.CharField(allow_null=True, help_text="Settings section that switches it on; null when on.")
    can_change = serializers.BooleanField()


@extend_schema_field(MemberEmailSerializer)
class MemberEmailField(serializers.Field):
    def __init__(self, **kwargs):
        super().__init__(read_only=True, source="*", **kwargs)

    def to_representation(self, space):
        cache = self.context.get("member_email")
        if cache is None or space.pk not in cache["spaces"]:
            cache = preload(self.context, [space])
        result = {family: _blocked_by(space, family, cache) for family in FAMILIES}
        result["can_change"] = any(result.values()) and self._may_change(space)
        return result

    def _may_change(self, space):
        user = getattr(self.context.get("request"), "user", None)
        if user is None or not user.is_authenticated:
            return False
        scope = self.context.get("member_email_editors")
        if scope is None:
            scope = self.context["member_email_editors"] = rbac.makerspaces_for_action(
                user, rbac.Action.MANAGE_MAKERSPACE)
        # The same narrowing answer the row already carries: a person limited to a unit reads, not changes.
        return ((scope is rbac.ALL or space.pk in scope)
                and not self.parent.fields["staff_limited"].to_representation(space))


def preload(context, spaces):
    """Two queries for a whole list of spaces; the field reads the answer from the context."""
    ids = {space.pk for space in spaces}
    channels = ChannelConfiguration.objects.filter(makerspace_id__in=ids, channel="email")
    boxes = NotificationPreference.objects.filter(makerspace_id__in=ids, channel="email", feature__in=FAMILIES)
    context["member_email"] = {
        "spaces": ids,
        "closed": {row.makerspace_id for row in channels if not (row.enabled and row.personal_enabled)},
        "boxes": {(row.makerspace_id, row.feature): row.enabled for row in boxes},
    }
    return context["member_email"]


def _blocked_by(space, family, cache):
    if not module_enabled(space, "email"):
        return "features"
    if space.pk in cache["closed"]:
        return "channels"
    if not cache["boxes"].get((space.pk, family), default_state(family, "email")):
        return "notifications"
    return None
