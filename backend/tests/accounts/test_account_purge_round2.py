"""aud-security-3-r2 F5, F6, F7 (decision 2278): a person's own details go with their account, whoever recorded them."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.accounts.account_deletion_discovery import tenant_ids
from apps.events.models import Event, EventSpeaker
from apps.machines.models import MachineServiceRequest
from apps.makerspaces.models import GuardianConsent, GuardianConsentTerms, InvitationRequest, MinorProfile
from tests.accounts import deletion_factories as f
from tests.accounts.test_account_purge import archived, run  # noqa: F401

pytestmark = pytest.mark.django_db


def _collected(owner, tenant, staff, name):
    job = f.service_job(owner, tenant, status="collected")
    MachineServiceRequest.objects.filter(pk=job.pk).update(collected_by=staff, collected_by_name=name)
    return job


def test_the_collectors_name_goes_with_the_jobs_owner_not_with_the_staff_member(archived):  # noqa: F811
    tenant, other = f.space(), f.identity()
    mine = _collected(archived, tenant, other, "Private Person")
    theirs = _collected(other, tenant, archived, "Other Maker")
    assert run(archived)["purged"] == 1
    mine.refresh_from_db()
    theirs.refresh_from_db()
    assert (mine.collected_by_name, mine.collected_by_id) == ("", other.pk)
    assert theirs.collected_by_name == "Other Maker"


@pytest.mark.parametrize("signed", [True, False])
def test_a_guardians_contacts_go_and_the_childs_record_stays(archived, signed):  # noqa: F811
    tenant, child = f.space(), f.identity()
    profile = MinorProfile.objects.create(
        makerspace=tenant, user=child, date_of_birth="2015-02-03", guardian_user=archived, guardian_name="Private Person",
        guardian_email=archived.email, guardian_phone="456")
    if signed:
        terms = GuardianConsentTerms.objects.create(makerspace=tenant, version="1", body="Terms")
        GuardianConsent.objects.create(
            profile=profile, makerspace=tenant, terms=terms, terms_version="1", method="guardian_account",
            guardian_user=archived, signed_name="Private Person", signed_at=timezone.now(),
            valid_until=timezone.now() + timedelta(days=30))
    assert tenant_ids(archived) == {tenant.pk}  # the guardian link is the only tie to this space
    assert run(archived)["purged"] == 1
    profile.refresh_from_db()
    assert (profile.guardian_email, profile.guardian_phone) == ("", "")
    assert profile.guardian_name == ("Private Person" if signed else "")
    assert profile.date_of_birth == "2015-02-03"


def test_an_invitation_request_is_blanked_without_any_other_tie_to_the_space(archived):  # noqa: F811
    tenant = f.space()
    type(archived).objects.filter(pk=archived.pk).update(email_verified_at=timezone.now())  # decision 2287
    archived.refresh_from_db()
    row = InvitationRequest.objects.create(makerspace=tenant, name="Private", email=archived.email.upper(), phone="1",
                                           message="Private")
    assert run(archived)["purged"] == 1
    row.refresh_from_db()
    assert row.name == row.email == row.phone == row.message == ""


def test_an_invitation_request_stays_when_the_address_was_never_confirmed(archived):  # noqa: F811
    tenant = f.space()
    type(archived).objects.filter(pk=archived.pk).update(email_verified_at=None)  # the fixture confirms it
    archived.refresh_from_db()
    InvitationRequest.objects.create(makerspace=tenant, name="Someone", email=archived.email)
    assert tenant.pk not in tenant_ids(archived)


def test_a_speakers_name_is_blanked_without_any_other_tie_to_the_space(archived):  # noqa: F811
    tenant, starts = f.space(), timezone.now() - timedelta(days=3)
    event = Event.objects.create(makerspace=tenant, title="Talks", starts_at=starts, ends_at=starts + timedelta(hours=1))
    speaker = EventSpeaker.objects.create(makerspace=tenant, event=event, user=archived, display_name="Private Person")
    assert run(archived)["purged"] == 1
    speaker.refresh_from_db()
    assert speaker.display_name == "Deleted member"
