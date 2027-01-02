"""GAP-MEMBER3B (1150): `member-account-renewal` and its photo presign over HTTP, exact statuses.

The member re-confirms the details the plan asks for, once per renewal: the first answer is 200 and audited with changed
KEYS only, the second is the exact 400, and a plan that asks for nothing refuses with the exact message and changes nothing.
"""
import json
from datetime import timedelta

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.makerspaces.membership_plan_services import create_term
from apps.makerspaces.models import MembershipRequest
from tests.accounts.reauth_helpers import force_recent_authenticate
from tests.makerspaces.test_flow_member_account_gmem3 import _self_service
from tests.makerspaces.test_renewal_conditions_960 import END, admitted
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db(transaction=True)


def _client(user):
    client = APIClient()
    force_recent_authenticate(client, user)
    return client


def _url(name, space):
    return reverse(name, args=[space.pk])


def test_the_member_reconfirms_once_the_second_confirmation_is_the_exact_400_and_only_keys_are_audited():
    space, _, applicant, plan, membership, _ = admitted("gm3x-reask", renewal_reask_answers=True, auto_renew=True)
    _self_service(space)
    create_term(None, membership, plan, starts_at=END - timedelta(days=10))
    client = _client(applicant)
    assert client.get(_url("member-account-renewal", space)).data["waiting_for"] == "you"
    empty = client.post(_url("member-account-renewal", space), {}, format="json")
    assert empty.status_code == 400
    done = client.post(_url("member-account-renewal", space), {"answers": {"why": "New project"}}, format="json")
    assert done.status_code == 200, done.data
    row = MembershipRequest.objects.filter(user=applicant, state="active").latest("pk")
    assert json.loads(row.application_answers)["answers"][0]["value"] == "New project"
    entry = AuditLog.objects.get(action="membership.answers_changed", meta__via="renewal")
    assert entry.meta["changed_keys"] == ["why"] and "New project" not in json.dumps(entry.meta)
    assert AuditLog.objects.filter(action="membership.renewal_reconfirmed").count() == 1
    again = client.post(_url("member-account-renewal", space), {"answers": {"why": "again"}}, format="json")
    assert again.status_code == 400 and "already confirmed" in str(again.data["detail"])
    assert AuditLog.objects.filter(action="membership.renewal_reconfirmed").count() == 1


def test_a_plan_that_asks_for_nothing_refuses_the_confirmation_and_the_photo_presign_with_the_exact_messages():
    space, _, applicant, plan, membership, _ = admitted("gm3x-noask", auto_renew=True)
    _self_service(space)
    create_term(None, membership, plan, starts_at=END - timedelta(days=10))
    client = _client(applicant)
    refused = client.post(_url("member-account-renewal", space), {"answers": {"why": "x"}}, format="json")
    assert refused.status_code == 400 and "does not ask you to confirm anything" in str(refused.data["detail"])
    photo = client.post(_url("member-account-renewal-photo", space), {"content_type": "image/png"}, format="json")
    assert photo.status_code == 400 and photo.data == {"detail": "Your plan does not ask for a renewal photo."}
    assert not AuditLog.objects.filter(action="membership.renewal_reconfirmed").exists()
