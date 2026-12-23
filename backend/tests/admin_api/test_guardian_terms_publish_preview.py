"""Line-web-02-r2 F5 (decision 2093): guardian-terms publish dry run and its recent re-authentication."""
import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.makerspaces import minors
from apps.makerspaces.models import GuardianConsentTerms
from tests.accounts.reauth_helpers import force_recent_authenticate, session_token
from tests.makerspaces.l4_helpers import features_off
from tests.makerspaces.test_minors_consent import _record, _setup, _sign
from tests.makerspaces.test_membership_j1 import user

pytestmark = pytest.mark.django_db(transaction=True)


def _client(actor, *, recent=True):
    client = APIClient()
    if recent:
        force_recent_authenticate(client, actor)
    else:
        client.force_authenticate(user=actor, token=session_token(actor))
    return client


def _url(space):
    return reverse("admin-guardian-terms", args=[space.pk])


def test_dry_run_counts_lapsing_consents_and_guardian_accounts_and_writes_nothing():
    space, staff, child = _setup("lw02r2-terms-preview")
    guardian = user("lw02r2-terms-guardian")
    signed = _record(space, staff, child, guardian_user=guardian)
    _sign(signed, staff)
    # The same guardian account for a second, unsigned minor: still one guardian account to e-mail.
    _record(space, staff, user("lw02r2-terms-child-2"), guardian_user=guardian)
    # A minor with only a named (account-less) guardian and a live consent: it lapses but nobody is e-mailed.
    _sign(_record(space, staff, user("lw02r2-terms-child-3"), guardian_name="Paper Guardian"), staff)
    # A cleared record counts for nothing.
    cleared = _record(space, staff, user("lw02r2-terms-child-4"), guardian_user=user("lw02r2-terms-guardian-4"))
    _sign(cleared, staff)
    minors.clear_minor(staff, cleared)
    audits = AuditLog.objects.count()
    response = _client(staff).post(_url(space), {"version": "v2", "body": "New text.", "dry_run": True}, format="json")
    assert response.status_code == 200, response.data
    assert response.data == {"consents_lapsing": 2, "guardians_emailed": 1}
    assert list(GuardianConsentTerms.objects.filter(makerspace=space).values_list("version", flat=True)) == ["v1"]
    assert AuditLog.objects.count() == audits
    # The publish's duplicate-version refusal is given by the dry run already, on the version field.
    taken = _client(staff).post(_url(space), {"version": "v1", "body": "Again.", "dry_run": True}, format="json")
    assert taken.status_code == 400 and "version" in taken.data


def test_publish_and_dry_run_need_a_recent_reauthentication():
    space, staff, _child = _setup("lw02r2-terms-reauth")
    for body in ({"version": "v2", "body": "New text.", "dry_run": True}, {"version": "v2", "body": "New text."}):
        refused = _client(staff, recent=False).post(_url(space), body, format="json")
        assert (refused.status_code, refused.data["code"]) == (403, "recent_reauth_required")
    assert list(GuardianConsentTerms.objects.filter(makerspace=space).values_list("version", flat=True)) == ["v1"]
    published = _client(staff).post(_url(space), {"version": "v2", "body": "New text."}, format="json")
    assert published.status_code == 201
    assert AuditLog.objects.filter(makerspace=space, action="membership.guardian_terms_published",
                                   meta__version="v2").count() == 1
    # A switched-off capability stays a plain 404 before any proof is asked for.
    features_off(space, "minors")
    hidden = _client(staff, recent=False).post(_url(space), {"version": "v3", "body": "x", "dry_run": True}, format="json")
    assert hidden.status_code == 404
