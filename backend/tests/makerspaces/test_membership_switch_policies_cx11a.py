"""Routeless membership policy switches change a real stored policy or term's behavior."""
from datetime import timedelta

import pytest
from django.apps import apps
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from tests.modules.switch_gap_helpers_cx11a import policy_cycle, restore
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot, world

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("key", ["application_form", "vouching", "join_contact_fields", "join_photo", "auto_renew"])
def test_stored_membership_policy_is_inert_off_and_restored_without_writes(key):
    from apps.makerspaces.membership_admission_settings import application_schema_for, vouching_on
    from apps.makerspaces.membership_join_fields import modes
    from apps.makerspaces.membership_renewals import automatic
    space, _, _, rows = world(False)
    policy, _ = apps.get_model("makerspaces", "MakerspaceMembershipSettings").objects.update_or_create(
        makerspace=space, defaults={"configured": True, "join_mode": "vouch", "application_schema": {"questions": []}})
    plan = rows["plan"]
    plan.join_photo, plan.join_phone, plan.join_state, plan.auto_renew = "required", "required", "required", True
    plan.save(update_fields=["join_photo", "join_phone", "join_state", "auto_renew"])
    term = apps.get_model("makerspaces", "MembershipTerm").objects.create(membership=rows["membership"], plan=plan,
        starts_at=timezone.now() - timedelta(days=30), ends_at=timezone.now() + timedelta(days=1))
    rows["membership"].makerspace = space
    if key == "application_form":
        read, on, off = lambda: application_schema_for(space, policy), policy.application_schema, None
    elif key == "vouching":
        read, on, off = lambda: vouching_on(space, policy), True, False
    elif key == "auto_renew":
        read, on, off = lambda: automatic(term), True, False
    else:
        read = lambda: modes(space, plan)
        on = {"photo": "required", "phone": "required", "state": "required"}
        off = {**on, **({"photo": "off"} if key == "join_photo" else {"phone": "hidden", "state": "hidden"})}
    policy_cycle(space, "membership." + key, read, on, off)


@pytest.mark.parametrize("key,values", [("plan_rules", {"rejoin_dues_rule": "never"}),
                                      ("member_numbers", {"member_number_pattern": "MEM-{SEQ:4}"})])
def test_routeless_setting_policy_refuses_changes_off_but_keeps_saved_values(key, values):
    from apps.makerspaces.membership_admission_settings_l4 import gate_settings
    space, _, _, _ = world(False)
    row = apps.get_model("makerspaces", "MakerspaceMembershipSettings").objects.get(makerspace=space)
    with no_writes():
        assert gate_settings(space, values, row) == values
    field, original = disable(space, "membership." + key)
    before = domain_snapshot()
    with no_writes(), pytest.raises(PermissionDenied) as error:
        gate_settings(space, values, row)
    assert (error.value.status_code, error.value.detail["code"]) == (403, "feature_disabled")
    assert error.value.detail["feature"] == "membership." + key
    stored = {name: getattr(row, name) for name in values}
    with no_writes():
        assert gate_settings(space, stored, row) == stored
    restore(space, field, original)
    with no_writes():
        assert gate_settings(space, values, row) == values
    assert domain_snapshot() == before


def test_insights_worker_skips_off_and_restores_same_report_schedule():
    from apps.makerspaces.membership_summary import schedule_for, set_enabled
    from apps.operations.report_registry import REPORT_REGISTRY
    from apps.operations.report_schedule_services import _skip_reason
    space, _, _, rows = world(False)
    set_enabled(rows["role"].member, space, True)
    schedule = schedule_for(space)
    schedule.report_key = "membership-renewals"
    schedule.save(update_fields=["report_key"])
    def read():
        current = type(schedule).objects.select_related("makerspace", "created_by").get(pk=schedule.pk)
        return _skip_reason(current, REPORT_REGISTRY[current.report_key])
    policy_cycle(space, "membership.insights", read, "", "feature_disabled:membership.insights")
