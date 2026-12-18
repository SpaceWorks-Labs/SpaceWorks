"""FLOW-MEMBER: replacing a minor's guardian must not leave the previous guardian's consent standing."""
import pytest

from apps.audit.models import AuditLog
from apps.makerspaces import minors
from apps.makerspaces.minors_guard import evaluate
from apps.makerspaces.models import GuardianConsent
from tests.makerspaces.test_membership_j1 import user
from tests.makerspaces.test_minors_consent import _born, _setup, _sign

pytestmark = pytest.mark.django_db(transaction=True)


def _consented(slug):
    makerspace, staff, child = _setup(slug, minors_may_borrow=True, guardian_must_be_present=False)
    first = user(f"{slug}-guardian-a")
    profile = minors.record_minor(staff, makerspace, child, date_of_birth=_born(15), guardian_user=first)
    _sign(profile, staff)
    assert evaluate(child, makerspace, "borrow") is None
    return makerspace, staff, child, profile, first


def test_naming_a_different_guardian_ends_the_previous_consent():
    makerspace, staff, child, profile, _first = _consented("flow-guardian-swap")
    second = user("flow-guardian-swap-b")
    minors.record_minor(staff, makerspace, child, date_of_birth=_born(15), guardian_user=second)
    assert GuardianConsent.objects.get(profile=profile).revoked_at is not None
    assert evaluate(child, makerspace, "borrow")[0] == "guardian_consent_expired"
    assert AuditLog.objects.filter(makerspace=makerspace, action="membership.guardian_consent_revoked",
                                   meta__reason="guardian_changed").count() == 1
    _sign(profile, staff, name="Second Guardian")
    assert evaluate(child, makerspace, "borrow") is None


def test_re_saving_the_same_guardian_keeps_the_consent():
    makerspace, staff, child, profile, first = _consented("flow-guardian-same")
    minors.record_minor(staff, makerspace, child, date_of_birth=_born(16), guardian_user=first)
    assert GuardianConsent.objects.get(profile=profile).revoked_at is None
    assert evaluate(child, makerspace, "borrow") is None


def test_revert_red_without_the_revocation_the_old_guardians_consent_still_clears_the_child(monkeypatch):
    """Revert-red (decision 1133): stub the fix out and show the pre-fix hole."""
    makerspace, staff, child, profile, _first = _consented("flow-guardian-revert")
    monkeypatch.setattr(minors, "_revoke_for_new_guardian", lambda *args, **kwargs: 0)
    minors.record_minor(staff, makerspace, child, date_of_birth=_born(15), guardian_user=user("flow-guardian-revert-b"))
    assert GuardianConsent.objects.get(profile=profile).revoked_at is None
    assert evaluate(child, makerspace, "borrow") is None  # the bug: a stranger's signature clears the child
