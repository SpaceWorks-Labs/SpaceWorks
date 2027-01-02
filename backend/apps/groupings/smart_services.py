"""Decision 960 (item 4): audited writes for smart groups. The stored definition is always the VALIDATED tree."""
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.translation import gettext

from apps.audit import services as audit
from apps.groupings.models import SmartGroup
from apps.groupings.services import GroupingError, locked_space
from apps.groupings.smart_schema import validate

MAX_SMART_GROUPS = 100


def _name_taken():
    return GroupingError("smart_group_name_taken", gettext("A smart group with this name already exists."))


def create_smart_group(actor, space, *, name, description="", definition=None):
    with transaction.atomic():
        space = locked_space(space)
        if SmartGroup.objects.filter(makerspace=space, archived_at__isnull=True).count() >= MAX_SMART_GROUPS:
            raise GroupingError("smart_group_limit", gettext("This space has too many smart groups."))
        clean = validate(definition, space)
        try:
            with transaction.atomic():
                group = SmartGroup.objects.create(makerspace=space, name=name, description=description,
                                                  definition=clean, created_by=actor)
        except IntegrityError:
            raise _name_taken() from None
        audit.record(actor, "grouping.smart_group_created", makerspace=space, target=group,
                     meta={"smart_group_id": group.pk})
        return group


def update_smart_group(actor, group, changes):
    with transaction.atomic():
        space = locked_space(group.makerspace_id)
        group = SmartGroup.objects.select_for_update().get(pk=group.pk, makerspace=space)
        changed = []
        if "definition" in changes:
            changes = {**changes, "definition": validate(changes["definition"], space)}
        for key in ("name", "description", "definition"):
            if key in changes and getattr(group, key) != changes[key]:
                setattr(group, key, changes[key])
                changed.append(key)
        if changed:
            try:
                with transaction.atomic():
                    group.save()
            except IntegrityError:
                raise _name_taken() from None
            audit.record(actor, "grouping.smart_group_updated", makerspace=space, target=group,
                         meta={"smart_group_id": group.pk, "fields": sorted(changed)})
        return group


class SmartGroupInUse(GroupingError):
    status_code = 409

    def __init__(self, plan_ids, *, eligibility, auto_approval):
        if eligibility or auto_approval:
            message = gettext("Remove this group from eligibility and auto-approval rules before archiving it.")
        else:
            message = gettext("A membership plan limits renewal to this group; clear it on those plans first.")
        super().__init__("smart_group_in_use", message)
        self.detail = {"code": "smart_group_in_use", "detail": self.detail["detail"], "plan_ids": plan_ids}


def _refuse_if_referenced(group):
    from apps.groupings.models_eligibility import EligibilityPolicy
    from apps.makerspaces.models import MembershipPlan
    from apps.makerspaces.models_admission import MakerspaceMembershipSettings
    ids = list(MembershipPlan.objects.filter(renewal_smart_group=group, archived_at__isnull=True)
               .order_by("pk").values_list("pk", flat=True)[:50])
    eligibility = EligibilityPolicy.objects.filter(makerspace_id=group.makerspace_id,
        rule__audience="smart_group", rule__smart_group_id=group.pk).exists()
    auto_approval = MakerspaceMembershipSettings.objects.filter(makerspace_id=group.makerspace_id,
        auto_approval_conditions__contains=[{"type": "smart_group", "smart_group_id": group.pk}]).exists()
    if ids or eligibility or auto_approval:
        raise SmartGroupInUse(ids, eligibility=eligibility, auto_approval=auto_approval)


def set_smart_group_archived(actor, group, archived):
    with transaction.atomic():
        space = locked_space(group.makerspace_id)
        group = SmartGroup.objects.select_for_update().get(pk=group.pk, makerspace=space)
        if (group.archived_at is not None) == archived:
            return group
        if archived:
            _refuse_if_referenced(group)
        elif SmartGroup.objects.filter(makerspace=space, archived_at__isnull=True).count() >= MAX_SMART_GROUPS:
            raise GroupingError("smart_group_limit", gettext("This space has too many smart groups."))
        group.archived_at = timezone.now() if archived else None
        try:
            with transaction.atomic():
                group.save(update_fields=["archived_at", "updated_at"])
        except IntegrityError:
            raise _name_taken() from None
        if archived:
            audit.record(actor, "grouping.smart_group_archived", makerspace=space, target=group,
                         meta={"smart_group_id": group.pk})
        else:
            audit.record(actor, "grouping.smart_group_restored", makerspace=space, target=group,
                         meta={"smart_group_id": group.pk})
        return group
