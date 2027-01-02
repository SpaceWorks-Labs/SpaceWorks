"""unit-scope-4 S2 (decision 2240): limited staff read the reminder, SMS and WhatsApp settings and change none."""
import pytest
from django.urls import reverse

from apps.integrations.models_reminder_routing import ReminderRoutingSettings
from tests.fixed_roles.helpers import staff_account
from tests.return_helpers import authenticated_client, make_space
from tests.unit_scope_helpers import confine, refused, units

pytestmark = pytest.mark.django_db(transaction=True)


def test_limited_staff_read_but_do_not_change_message_settings():
    space = make_space("us4-messages")
    space.enabled_modules = sorted({*(space.enabled_modules or []), "notifications", "sms", "whatsapp"})
    space.save(update_fields=["enabled_modules"])
    boss, lead = staff_account(space, "messages-boss"), staff_account(space, "messages-lead")
    api, whole = authenticated_client(lead), authenticated_client(boss)
    urls = {name: reverse(name, kwargs={"makerspace_id": space.pk})
            for name in ("reminder-messaging", "messaging-settings")}
    routing = {"routing": {"application_waiting_after_days": 9}}
    assert api.patch(urls["reminder-messaging"], routing, format="json").status_code == 200  # as before
    confine(space, lead, units(space)[0])
    for url in urls.values():
        assert api.get(url).status_code == 200
        assert refused(api.patch(url, {}, format="json"))
    assert api.get(urls["reminder-messaging"]).data["can_edit"] is False  # the screen's own hint
    assert whole.get(urls["reminder-messaging"]).data["can_edit"] is True
    routing["routing"]["application_waiting_after_days"] = 3
    assert refused(api.patch(urls["reminder-messaging"], routing, format="json"))
    assert ReminderRoutingSettings.objects.get(makerspace=space).application_waiting_after_days == 9
    assert whole.patch(urls["reminder-messaging"], routing, format="json").status_code == 200
    retired = whole.patch(urls["messaging-settings"], {}, format="json")  # the old write route only says where it went
    assert (retired.status_code, retired.data["code"]) == (410, "legacy_messaging_retired")
