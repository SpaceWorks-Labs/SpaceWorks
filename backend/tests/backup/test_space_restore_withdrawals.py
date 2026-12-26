"""Decision 2348 against the real rows and triggers: what somebody withdrew since the backup stays withdrawn (PostgreSQL, MinIO)."""

import pytest
from django.utils import timezone

from apps.makerspaces.models import MakerspaceMembership, MemberProfile, MembershipConsent, MembershipErasureRequest
from apps.makerspaces.models_membership_records import MembershipRecord
from apps.makerspaces.models_membership_summary import MembershipSummaryOptOut
from apps.notifications.models import MemberNotificationPreference
from apps.presence.models import PresencePreference
from tests.backup.space_restore_helpers import make_user, seed_space
from tests.backup.test_space_restore_flow import _backup, _superadmin, restore_keys  # noqa: F401  (fixture)
from tests.backup.test_space_restore_pictures import _join, _restore
from tests.encryption.conftest import enabled_encryption

pytestmark = pytest.mark.django_db(transaction=True)


def _count(report, label):
    return next((row["count"] for row in report["withdrawals_kept"] if row["label"] == label), 0)


def test_withdrawals_since_the_backup_survive_a_restore(restore_keys):  # noqa: F811
    with enabled_encryption():
        root = _superadmin()
        ann = make_user("ann-withdraws")
        space, _request = seed_space("restore-withdrawals", ann)
        mine = MakerspaceMembership.objects.get(makerspace=space, user=ann)
        ben = _join(space, "ben-keeps")
        theirs = MakerspaceMembership.objects.get(makerspace=space, user=ben)
        consents = {row.pk: MembershipConsent.objects.create(
            makerspace=space, membership=row, purpose="news", given_at=timezone.now()) for row in (mine, theirs)}
        profile, _created = MemberProfile.objects.update_or_create(
            membership=mine, defaults={"public_visible": True, "public_consented_at": timezone.now(), "bio": "Hello"})
        preference = MemberNotificationPreference.objects.create(
            makerspace=space, user=ann, feature="events", channel="email", enabled=True)
        archive = _backup(space, root)

        MembershipConsent.objects.filter(pk=consents[mine.pk].pk).update(withdrawn_at=timezone.now())
        MemberProfile.objects.filter(pk=profile.pk).update(public_visible=False, public_consented_at=None, bio="")
        MemberNotificationPreference.objects.filter(pk=preference.pk).update(enabled=False)
        MembershipSummaryOptOut.objects.create(makerspace=space, user=ann)
        PresencePreference.objects.create(makerspace=space, account=ann, hide_on_display=True)
        done = _restore(root, space, archive)

        assert MembershipConsent.objects.get(pk=consents[mine.pk].pk).withdrawn_at
        assert MembershipConsent.objects.get(pk=consents[theirs.pk].pk).withdrawn_at is None
        profile.refresh_from_db()
        assert (profile.public_visible, profile.public_consented_at, profile.bio) == (False, None, "")
        assert not MemberNotificationPreference.objects.get(pk=preference.pk).enabled
        assert MembershipSummaryOptOut.objects.filter(makerspace=space, user=ann).exists()
        assert PresencePreference.objects.get(makerspace=space, account=ann).hide_on_display
        for label in ("makerspaces.MembershipConsent", "makerspaces.MemberProfile", "makerspaces.MembershipSummaryOptOut",
                      "notifications.MemberNotificationPreference", "presence.PresencePreference"):
            assert (_count(done.preview, label), _count(done.report, label)) == (1, 1), label


def test_a_membership_erased_since_the_backup_stays_erased(restore_keys):  # noqa: F811
    from apps.makerspaces.membership_erasure import approve
    from apps.makerspaces.membership_records import update_record
    from tests.makerspaces.l4_helpers import features_on

    with enabled_encryption():
        root = _superadmin()
        space, _request = seed_space("restore-erased", make_user("erased-first"))
        features_on(space, "erasure", "records")
        cara = _join(space, "cara-erased")
        membership = MakerspaceMembership.objects.get(makerspace=space, user=cara)
        update_record(root, membership, {"staff_notes": "Allergic to nuts"})
        MemberProfile.objects.update_or_create(membership=membership, defaults={"bio": "Hello"})
        archive = _backup(space, root)
        request = MembershipErasureRequest.objects.create(makerspace=space, membership=membership)
        approve(root, request)
        _restore(root, space, archive)

        membership.refresh_from_db()
        assert membership.status == "revoked"
        assert MembershipErasureRequest.objects.get(pk=request.pk).status == "approved"
        assert not MemberProfile.objects.filter(membership=membership).exists()
        assert not MembershipRecord.objects.filter(membership=membership).exclude(staff_notes="").exists()


def test_a_renewal_stopped_since_the_backup_is_not_charged_again(restore_keys):  # noqa: F811
    from datetime import timedelta
    from decimal import Decimal

    from apps.makerspaces.membership_plan_services import create_term
    from apps.makerspaces.membership_renewals import automatic
    from apps.makerspaces.models import MembershipPlan, MembershipTerm
    from tests.makerspaces.l4_helpers import features_on

    with enabled_encryption():
        root = _superadmin()
        space, _request = seed_space("restore-renewal", make_user("renewal-first"))
        features_on(space, "auto_renew")
        plan = MembershipPlan.objects.create(makerspace=space, name="Monthly", interval="custom_days", custom_days=30,
                                             amount=Decimal("10.00"), currency="usd", auto_renew=True)
        terms = {}
        for name in ("dora-stops", "eli-stays"):
            row = MakerspaceMembership.objects.get(makerspace=space, user=_join(space, name))
            terms[name] = create_term(root, row, plan, starts_at=timezone.now() - timedelta(days=5), price=plan.amount).pk
        archive = _backup(space, root)
        MakerspaceMembership.objects.filter(terms__pk=terms["dora-stops"]).update(renewal_cancelled_at=timezone.now())
        done = _restore(root, space, archive)

        renews = {name: automatic(MembershipTerm.objects.select_related("plan", "membership__makerspace").get(pk=pk))
                  for name, pk in terms.items()}
        assert renews == {"dora-stops": False, "eli-stays": True}
        label = "makerspaces.MakerspaceMembership"
        assert (_count(done.preview, label), _count(done.report, label)) == (1, 1)
