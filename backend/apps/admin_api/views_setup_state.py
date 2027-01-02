"""Read-only first-run progress, derived from tenant rows rather than browser ticks."""
from django.db.models import F, Q
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.accounts.models_staff_invitations import StaffInvitation
from apps.admin_api.permissions import IsActiveStaff, gate_local_action
from apps.audit.models import AuditLog
from apps.inventory.models import InventoryProduct
from apps.makerspaces.models import MakerspaceWaiver, MembershipPlan
from apps.makerspaces.platform import module_enabled
from apps.makerspaces.servability import servable_queryset
from apps.openapi_errors import errors


class SetupStateSerializer(serializers.Serializer):
    profile_set = serializers.BooleanField()
    logo_set = serializers.BooleanField()
    hours_set = serializers.BooleanField()
    first_item_added = serializers.BooleanField()
    staff_invited = serializers.BooleanField()
    modules_chosen = serializers.BooleanField()
    contact_email_set = serializers.BooleanField()
    public_page_published = serializers.BooleanField()
    plan_created = serializers.BooleanField(allow_null=True, help_text="Null while Membership is off.")
    waiver_published = serializers.BooleanField(allow_null=True, help_text="Null while Membership is off.")


def invitations_of_others(user):
    """Invitations this person did not receive: being invited yourself is not "staff invited" (decision 2263c)."""
    return StaffInvitation.objects.filter(revoked_at__isnull=True).exclude(Q(accepted_by=user) | Q(account=user))


class MakerspaceSetupStateView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Makerspaces"], summary="Read derived makerspace setup progress",
                   description="`staff_invited` counts invitations of other people, not the caller's own.",
                   request=None, responses={200: SetupStateSerializer, **errors(401, 403, 404)})
    def get(self, request, makerspace_id):
        action = rbac.Action.MANAGE_MAKERSPACE
        space = gate_local_action(request.user, action, servable_queryset(), field="id", pk=makerspace_id)  # 593
        def scoped(query):
            return rbac.scope_by_action(request.user, action, query).filter(makerspace=space)

        hours = space.opening_hours or {}
        data = {
            "profile_set": bool(space.name.strip() and space.location.strip()),
            "logo_set": bool(space.logo_key),
            "hours_set": bool(hours.get("weekly") or hours.get("exceptions")),
            "first_item_added": scoped(InventoryProduct.objects.all()).exists(),
            "staff_invited": scoped(invitations_of_others(request.user)).exists(),
            # Defaults are installed automatically: they do not prove a choice.
            "modules_chosen": scoped(AuditLog.objects.filter(action="makerspace.setup_areas_applied")).exists()
            or scoped(AuditLog.objects.filter(
                action="makerspace.capabilities_changed", meta__before__has_key="modules", meta__after__has_key="modules",
            ).exclude(meta__before__modules=F("meta__after__modules"))).exists(),
        }
        members = module_enabled(space, "membership")
        data.update(
            contact_email_set=bool((space.branding_config or {}).get("support_email")),
            public_page_published=space.public_site_enabled,
            plan_created=scoped(MembershipPlan.objects.filter(is_active=True)).exists() if members else None,
            waiver_published=scoped(MakerspaceWaiver.objects.filter(is_active=True)).exists() if members else None,
        )
        response = Response(SetupStateSerializer(data).data)
        response["Cache-Control"] = "no-store"
        return response
