"""Shared audited timing-policy writer for the staff editor and setup."""
from apps.accounts import rbac
from apps.core.lock_order import lock_domain_parent
from apps.admin_api.permissions import require_action
from apps.audit import services as audit
from apps.integrations.models_timing import NotificationTimingPolicy
from apps.integrations.serializers_timing import TimingPolicySerializer
from apps.makerspaces.guards import require_module, require_module_locked
from apps.tenant_migration.gate_runtime import tenant_write


def update_policy(actor, space, values):
    require_action(actor, rbac.Action.MANAGE_MAKERSPACE, space.pk)
    serializer = TimingPolicySerializer(data=values, partial=True)
    from apps.makerspaces.settings_validation import validate_settings as validate
    validate(serializer)
    with tenant_write(space.pk):
        space = require_module_locked(space, "notifications")
        if any(key.startswith("reimbursement.") for key in serializer.validated_data.get("event_options", {})):
            require_module(space, "events")
            require_module(space, "event_reimbursements")
        from apps.makerspaces.settings_authority import assert_setting_write
        assert_setting_write(actor, space, "notifications", "notifications.timing")
        policy = lock_domain_parent((space.pk,), NotificationTimingPolicy.objects.all(), role="write").first()
        policy = policy or NotificationTimingPolicy(makerspace=space)
        changed = []
        for name, value in serializer.validated_data.items():
            if name == "bounce_secret":
                policy.set_bounce_secret(value)
                changed.append(name)
            elif getattr(policy, name) != value:
                setattr(policy, name, value)
                changed.append(name)
        if changed or not policy.pk:
            policy.full_clean()
            policy.save()
            audit.record(actor, "notification.timing_updated", makerspace=space, target=policy,
                         meta={"fields": sorted(changed)})
            if set(changed) & {"quiet_start", "quiet_end", "channels"}:
                from .notification_personal_quiet import release
                release(space)
    return policy
