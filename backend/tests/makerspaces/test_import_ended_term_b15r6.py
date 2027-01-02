"""backend-B15-r6 F2 end to end (PostgreSQL): the card says expired, the register lapsed, renewal does nothing."""
import pytest
from django.urls import reverse
from django.utils import timezone

from apps.card_designs.holders_member import term_state
from apps.makerspaces.membership_renewals import run_membership_renewals
from apps.makerspaces.membership_services import claim_invitation
from apps.makerspaces.membership_term_history import standing
from apps.makerspaces.models import ImportedMember, MembershipPlan, MembershipTerm
from apps.payments.models import Payment
from tests.admin_api.test_member_import import _person, _space, _upload

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("archived", [False, True])
@pytest.mark.parametrize("start", ["2023-01-01", ""])
def test_an_ended_import_is_an_expired_term(start, archived):
    space, client = _space(f"imp-ended-{len(start)}")
    MembershipPlan.objects.filter(makerspace=space).update(auto_renew=True)
    text = f"Email,Plan,Start date,End date\nasha@example.test,Monthly,{start},2024-06-30\n"
    assert client.post(reverse("admin-member-import-apply", args=[space.pk]), {"file": _upload(text)},
                       format="multipart").status_code == 200
    if archived:  # between the import and the accepting (r7 F1)
        MembershipPlan.objects.filter(makerspace=space).update(is_active=False, archived_at=timezone.now())
    person = _person(f"imp-ended-{len(start)}-a", "asha@example.test", email_verified_at=timezone.now())
    membership = claim_invitation(person, ImportedMember.objects.get(makerspace=space).invitation_id)
    term = membership.terms.get()
    assert (membership.status, term.status) == ("active", "expired")
    assert term_state(membership) == ("ended", None) and standing(term, timezone.now()) == "lapsed"
    assert [(row.status, row.effective_at) for row in term.status_events.order_by("pk")] == [
        ("active", term.starts_at), ("lapsed", term.ends_at)]  # r7 L1: no grace, the term's own end
    run_membership_renewals(makerspace_id=space.pk)
    assert MembershipTerm.objects.filter(membership=membership).count() == 1
    assert not Payment.objects.filter(makerspace=space).exists()
