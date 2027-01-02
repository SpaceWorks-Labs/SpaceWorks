"""Operational template editing never exposes required security wording."""
import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.integrations.models import EmailTemplate
from apps.integrations.notification_catalog_money import REIMBURSEMENT_EVENTS, PAYOUT_EVENTS, template_key
from tests.accounts.account_factories import make_staff
from tests.accounts.reauth_helpers import force_recent_authenticate
from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db
BODY = {"subject": "Notice from {{ makerspace.name }}", "text_body": "Review your account.", "html_body": "", "is_active": True}


def url(space, stream, audience, key):
    return reverse("admin-email-template-detail", kwargs={"makerspace_id": space.pk, "stream": stream,
                                                         "audience": audience, "key": key})


def test_every_money_template_is_editable_only_in_its_own_domain_and_tenant():
    space = make_space("money-template-choices")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"events", "event_reimbursements", "email"})
    space.save(update_fields=["enabled_modules"])
    manager = make_staff(space, username="money-template-manager")
    client = APIClient()
    force_recent_authenticate(client, manager)
    for stream, events in [("events", REIMBURSEMENT_EVENTS), ("payments", PAYOUT_EVENTS)]:
        for event in events:
            staff = event in {"reimbursement.queue", "reimbursement.claim_submitted", "reimbursement.claim_appealed", "event_payout.payee_review_required"}
            target = url(space, stream, "staff" if staff else "requester", template_key(event))
            response = client.patch(target, BODY, format="json")
            assert response.status_code == 200, (event, response.data)
            assert response.data["subject"] == BODY["subject"]
    assert EmailTemplate.objects.filter(makerspace=space).count() == len(REIMBURSEMENT_EVENTS) + len(PAYOUT_EVENTS)
    foreign = make_staff(make_space("foreign-template-space"), username="foreign-template-manager")
    force_recent_authenticate(client, foreign)
    response = client.patch(url(space, "payments", "requester", "payout_approved"), BODY, format="json")
    assert (response.status_code, response.data["code"]) == (404, "not_found")
    force_recent_authenticate(client, manager)
    space.enabled_modules.remove("event_reimbursements")
    space.save(update_fields=["enabled_modules"])
    target = url(space, "events", "requester", "reimb_requested")
    response = client.patch(target, BODY, format="json")
    assert (response.status_code, response.data["code"]) == (404, "module_disabled")
    space.enabled_modules.append("event_reimbursements")
    space.save(update_fields=["enabled_modules"])
    assert client.get(target).status_code == 200
    assert EmailTemplate.objects.get(makerspace=space, key="reimb_requested").subject == BODY["subject"]


@pytest.mark.parametrize("role", ["inventory_manager", "machine_manager", "event_manager", "booking_manager",
                                  "handover", "technician", "shop_manager", "fundraising"])
def test_nonmanagers_cannot_edit_operational_authority_wording(role):
    space = make_space("authority-template-" + role)
    user = make_staff(space, username="authority-editor-" + role, role_slug=role)
    client = APIClient()
    force_recent_authenticate(client, user)
    response = client.patch(url(space, "accounts", "staff", "staff_role_changed"), BODY, format="json")
    assert (response.status_code, response.data["code"]) == (403, "permission_denied")
    assert EmailTemplate.objects.count() == 0


def test_security_confirmation_has_no_tenant_editable_template():
    space = make_space("fixed-security-wording")
    manager = make_staff(space, username="security-wording-manager")
    client = APIClient()
    force_recent_authenticate(client, manager)
    response = client.patch(url(space, "account", "requester", "security_password_changed"), BODY, format="json")
    assert (response.status_code, response.data["code"]) == (404, "not_found")
    assert EmailTemplate.objects.count() == 0


def test_pass_one_and_two_editors_are_enrolled_without_enabling_channels():
    from apps.integrations.notification_catalog_authority import EVENTS as authority
    from apps.integrations.notification_catalog_operations import EVENTS as operations
    from apps.integrations.notification_catalog_outcomes import BOOKING_EVENTS, HARDWARE_EVENTS
    from apps.integrations.notification_catalog_programme_updates import PROGRAMME_UPDATES
    from apps.makerspaces.module_registry import BY_KEY
    from apps.makerspaces.settings_authority_registry import setting_keys

    for module, events in (
        ("events", tuple(template_key(event) for event in REIMBURSEMENT_EVENTS) + tuple(PROGRAMME_UPDATES)),
        ("payments", tuple(template_key(event) for event in PAYOUT_EVENTS)),
        ("inventory", HARDWARE_EVENTS), ("bookings", BOOKING_EVENTS),
        ("notifications", authority + operations),
    ):
        assert {"notifications.template." + event for event in events} <= set(setting_keys(module))
    assert "notifications.timing" in setting_keys("notifications")
    for key in ("email", "notifications", "sms", "whatsapp", "mobile"):
        assert BY_KEY[key].default_enabled is False
        assert BY_KEY[key].is_core is False


def test_reimbursement_editor_requires_delegation_and_obeys_space_manager_lock():
    from apps.makerspaces.models_settings_authority import ModuleSettingLock, ModuleSettingsGrant

    space = make_space("delegated-notice-editor")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"events", "event_reimbursements", "email"})
    space.save(update_fields=["enabled_modules"])
    manager = make_staff(space, username="notice-settings-manager")
    editor = make_staff(space, username="notice-settings-editor", role_slug="event_manager")
    client = APIClient()
    force_recent_authenticate(client, editor)
    target = url(space, "events", "requester", "reimb_requested")
    response = client.patch(target, BODY, format="json")
    assert (response.status_code, response.data["code"]) == (403, "setting_not_delegated")
    assert EmailTemplate.objects.filter(makerspace=space).count() == 0
    ModuleSettingsGrant.objects.create(makerspace=space, module="events", grantee=editor, granted_by=manager)
    response = client.patch(target, BODY, format="json")
    assert response.status_code == 200, response.data
    assert response.data["subject"] == BODY["subject"]
    ModuleSettingLock.objects.create(makerspace=space, setting_key="notifications.template.reimb_requested",
                                     locked_by=manager)
    response = client.patch(target, {**BODY, "subject": "Blocked replacement"}, format="json")
    assert (response.status_code, response.data["code"]) == (403, "setting_locked")
    assert EmailTemplate.objects.get(makerspace=space, key="reimb_requested").subject == BODY["subject"]
