from datetime import timedelta

import pytest
from django.forms.models import model_to_dict
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.machines.models import Machine, MachineDowntime, MachineType
from apps.makerspaces.models_membership_freeze import MembershipFreeze
from tests.fixed_roles.helpers import staff_account
from tests.makerspaces.test_membership_plans import member
from tests.modules.switch_matrix_helpers import live_space
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    "module,feature,code",
    [("machines", "safety.tagout", "tagout_open"), ("membership", "membership.freeze", "pauses_active")],
)
def test_uninstall_refuses_live_safety_or_membership_hold(module, feature, code):
    modules = {module, "member_accounts"} if module == "membership" else {module}
    space = live_space("fp2-uninstall", modules, {feature})
    actor = staff_account(space, "fp2-uninstall-manager", "space_manager")
    if module == "machines":
        kind = MachineType.objects.create(makerspace=space, slug="saw", name="Saw")
        machine = Machine.objects.create(makerspace=space, machine_type=kind, name="Saw")
        hold = MachineDowntime.objects.create(makerspace=space, machine=machine, kind="tagout", reason="Safety hold")
    else:
        membership = member("fp2-paused", space)
        now = timezone.now()
        hold = MembershipFreeze.objects.create(
            makerspace=space, membership=membership, starts_at=now, resume_at=now + timedelta(days=7),
        )
    before = space.enabled_modules, space.enabled_features, model_to_dict(hold), AuditLog.objects.count()

    response = authenticated_client(actor).post(
        reverse("admin-module-uninstall", args=[space.pk]), {"key": module}, format="json",
    )

    assert (response.status_code, response.json()["code"]) == (409, code)
    space.refresh_from_db()
    hold.refresh_from_db()
    assert (space.enabled_modules, space.enabled_features, model_to_dict(hold), AuditLog.objects.count()) == before
