"""Decision 535: compare the whole policy before attempting any write."""
import pytest

from apps.audit.models import AuditLog
from apps.makerspaces.community_policy import CommunityError, update_policy
from apps.makerspaces.models import CommunityPolicy
from tests.accounts.account_factories import make_staff
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership]
FIELDS = (
    ("membership.minors", "consent_valid_days"),
    ("membership.volunteer_credit", "volunteer_minutes_per_credit"),
    ("membership.join_funnel", "join_followup_delay_hours"),
)


@pytest.mark.parametrize("key,field", FIELDS)
@pytest.mark.parametrize("persisted", [False, True])
def test_unchanged_disabled_policy_never_saves_or_audits(key, field, persisted):
    space = live_space("policy-noop", MODULE_KEYS)
    actor = make_staff(space, username="policy-manager", access_status="active")
    policy = CommunityPolicy(makerspace=space)
    if persisted:
        policy.save()
    disable(space, key)
    before = domain_snapshot()
    with no_writes():
        result = update_policy(actor, space, {field: getattr(policy, field)})
    assert getattr(result, field) == getattr(policy, field)
    assert result.pk == policy.pk
    assert domain_snapshot() == before


@pytest.mark.parametrize("key,field", FIELDS)
def test_mixed_policy_refuses_changed_disabled_field_before_any_write(key, field):
    space = live_space("policy-mixed", MODULE_KEYS)
    actor = make_staff(space, username="policy-manager", access_status="active")
    policy = CommunityPolicy.objects.create(makerspace=space)
    other = next(name for other_key, name in FIELDS if other_key != key)
    disable(space, key)
    before = domain_snapshot()
    with no_writes(), pytest.raises(CommunityError) as caught:
        # 15: the smallest step every one of these settings accepts (a volunteer block is 0 or at least 15 minutes).
        update_policy(actor, space, {other: getattr(policy, other) + 15, field: getattr(policy, field) + 15})
    assert (caught.value.status_code, caught.value.error_code) == (403, "feature_disabled")
    assert domain_snapshot() == before


def test_unchanged_disabled_field_allows_one_real_enabled_change_and_one_audit():
    space = live_space("policy-change", MODULE_KEYS)
    actor = make_staff(space, username="policy-manager", access_status="active")
    policy = CommunityPolicy.objects.create(makerspace=space)
    disable(space, "membership.minors")
    expected = policy.join_followup_delay_hours + 1
    result = update_policy(actor, space, {"consent_valid_days": policy.consent_valid_days,
        "join_followup_delay_hours": expected})
    policy.refresh_from_db()
    assert (result.pk, policy.join_followup_delay_hours, result.join_followup_delay_hours, policy.updated_by_id) == (
        policy.pk, expected, expected, actor.pk)
    assert list(AuditLog.objects.filter(makerspace=space, actor=actor,
        action="makerspace.community_policy_updated").values_list("action", "meta")) == [
        ("makerspace.community_policy_updated", {"fields": ["join_followup_delay_hours"]})]
    before = domain_snapshot()
    with no_writes():
        update_policy(actor, space, {"join_followup_delay_hours": policy.join_followup_delay_hours})
    assert domain_snapshot() == before
