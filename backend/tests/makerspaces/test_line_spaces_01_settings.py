import pytest
from rest_framework.exceptions import NotFound

from apps.makerspaces import closed_notice, community_policy
from apps.makerspaces.models import CommunityPolicy, Makerspace
from apps.makerspaces.settings_authority import SettingWriteRefused
from tests.makerspaces.test_archive_requests import manager, user
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space

pytestmark = pytest.mark.django_db


def test_closed_notice_rechecks_the_switch_after_loading_the_locked_space():
    space = live_space("stale-closed-notice", MODULE_KEYS)
    feature = closed_notice.FEATURE
    space.enabled_features = sorted(set(space.enabled_features) | {feature})
    space.save(update_fields=["enabled_features"])
    actor = manager(space, "banner-manager")
    Makerspace.objects.filter(pk=space.pk).update(enabled_features=[
        key for key in space.enabled_features if key != feature
    ])

    with pytest.raises(NotFound) as refusal:
        closed_notice.save_notice(actor, space, {"public_closed_notice": "Closed"})

    assert (refusal.value.status_code, refusal.value.detail["code"]) == (404, "capability_disabled")
    space.refresh_from_db()
    assert space.public_closed_notice == ""


def test_community_policy_rejects_changes_after_switch_off_and_from_non_staff():
    space = live_space("stale-community-policy", MODULE_KEYS)
    feature = "membership.minors"
    space.enabled_features = sorted(set(space.enabled_features) | {feature})
    space.save(update_fields=["enabled_features"])
    changed = {"consent_valid_days": 30}
    with pytest.raises(SettingWriteRefused) as unauthorized:
        community_policy.update_policy(user("policy-non-staff"), space, changed)
    assert (unauthorized.value.status_code, unauthorized.value.detail["code"]) == (403, "setting_not_delegated")

    actor = manager(space, "stale-policy-space-manager")
    Makerspace.objects.filter(pk=space.pk).update(enabled_features=[
        key for key in space.enabled_features if key != feature
    ])
    with pytest.raises(community_policy.CommunityError) as disabled:
        community_policy.update_policy(actor, space, changed)

    assert (disabled.value.status_code, disabled.value.detail["code"]) == (403, "feature_disabled")
    assert not CommunityPolicy.objects.filter(makerspace=space).exists()
