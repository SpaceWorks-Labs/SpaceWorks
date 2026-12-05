"""GAP-MEMBER2C (decisions 1169, 1174): email-log retry and email-template reset in each role, plus the reset state.

* the retry route refuses anonymous 401 and a plain member 404 (same as an unknown id), and changes nothing;
* resetting a template as an Inventory Manager is refused 403 `permission_denied` for the printing stream, which that
  role does not hold, while its own hardware stream resets; anonymous is 401 and a plain member 403;
* a template that was already reset (no override row) resets again to the same built-in default with no row left.
"""
import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.integrations.email_templates_registry import get_entry
from apps.integrations.models import EmailLog, EmailTemplate
from apps.makerspaces.models import MakerspaceMembership
from tests.accounts.account_factories import make_membership
from tests.return_helpers import authenticated_client, make_space, make_user
from tests.test_email_templates_api import client_for, detail_url, full_payload, make_member, reset_url

pytestmark = pytest.mark.django_db
HARDWARE = ("hardware", "requester", "request_received")
PRINTING = ("printing", "requester", "submitted")


def _plain_member(space, name):
    user = make_user(name, access_status=User.AccessStatus.ACTIVE)
    make_membership(user, space)
    return user


def test_email_log_retry_refuses_anonymous_and_a_plain_member_and_changes_nothing():
    space = make_space("gm2c-retry-roles")
    log = EmailLog.objects.create(makerspace=space, to_email="a@example.com", subject="S", text_body="Body",
                                  status=EmailLog.Status.FAILED, error="smtp unavailable")
    url = f"/api/v1/admin/makerspace/{space.pk}/email-logs/{log.pk}/retry"
    assert APIClient().post(url).status_code == 401
    member = authenticated_client(_plain_member(space, "gm2c-retry-member"))
    unknown = member.post(f"/api/v1/admin/makerspace/{space.pk}/email-logs/987654/retry")
    plain = member.post(url)  # a plain member holds no staff standing: concealed exactly like an unknown id
    assert (plain.status_code, plain.json()) == (unknown.status_code, unknown.json()) == (404, unknown.json())
    log.refresh_from_db()
    assert (log.status, log.error, log.attempts) == (EmailLog.Status.FAILED, "smtp unavailable", 0)


def test_template_reset_is_refused_to_a_role_without_the_stream_and_to_anonymous_and_a_plain_member():
    space = make_space("gm2c-reset-roles")
    manager = make_member("gm2c-reset-inventory", space, MakerspaceMembership.Role.INVENTORY_MANAGER)
    EmailTemplate.objects.create(makerspace=space, stream="printing", audience="requester", key="submitted",
                                 subject="Kept", text_body="Kept", html_body="", is_active=True)
    url = reset_url(space, *PRINTING)
    refused = client_for(manager).post(url)
    assert (refused.status_code, refused.data["code"]) == (403, "permission_denied")
    assert APIClient().post(url).status_code == 401
    assert authenticated_client(_plain_member(space, "gm2c-reset-member")).post(url).status_code == 403
    assert EmailTemplate.objects.get(makerspace=space, stream="printing").subject == "Kept"


def test_a_template_already_reset_resets_again_to_the_built_in_default_and_leaves_no_row():
    space = make_space("gm2c-reset-twice")
    manager = make_member("gm2c-reset-twice-mgr", space, MakerspaceMembership.Role.INVENTORY_MANAGER)
    client = client_for(manager)
    assert client.patch(detail_url(space, *HARDWARE), full_payload(), format="json").status_code == 200
    default = get_entry(*HARDWARE)
    for _ in range(2):
        reset = client.post(reset_url(space, *HARDWARE))
        assert reset.status_code == 200
        assert reset.data["is_overridden"] is False and reset.data["subject"] == default.default_subject
        assert EmailTemplate.objects.filter(makerspace=space).count() == 0
