"""unit-scope-2 F5, F8, S1-S4 (decision 2252): whole-space settings are read, never changed, by staff limited to a unit."""
import pytest
from django.urls import reverse

from apps.integrations.models import EmailLog
from tests.admin_api.unit_scope_3_support import forbids, three

pytestmark = pytest.mark.django_db(transaction=True)

#: (route, method, body): each write answers 403 `unit_scope_forbids` to the limited manager, before the body is judged.
WRITES = [
    ("admin-makerspace-archive-requests", "post", {"reason": "Closing"}),
    ("admin-makerspace-hosting-invoices", "patch", {}),
    ("admin-makerspace-security-settings", "patch", {}),
    ("admin-membership-summary", "put", {"enabled": True}),
    ("admin-notification-destinations", "post", {"name": "x"}),
    ("admin-notification-rules", "patch", {"changes": []}),
    ("admin-api-settings", "patch", {}),
    ("admin-makerspace-logo", "post", {}),
    ("admin-makerspace-cover", "post", {}),
    ("makerspace-verify-domain", "post", {}),
    ("admin-makerspace-profile", "patch", {"default_currency": "USD", "confirm_reprice": True}),
    ("admin-makerspace-subdomain-request", "post", {"requested_label": "us2-taken"}),
]


def _call(client, world, route, method, body, **kwargs):
    return getattr(client, method)(world.url(route, **kwargs), body, format="json")


def test_a_limited_manager_changes_no_whole_space_setting(monkeypatch):
    monkeypatch.setattr("apps.managed_hosting.views_space.require_plans_enabled", lambda: None)
    world, lead, boss, unlimit = three("us2-settings", "membership.monthly_summary", modules=("notifications", "email"))
    open_writes = [route for route, method, body in WRITES if not forbids(_call(lead, world, route, method, body))]
    assert open_writes == []
    assert forbids(_call(lead, world, "admin-eligibility-area", "put", {}, area="booking"))
    refused_boss = [route for route, method, body in WRITES if forbids(_call(boss, world, route, method, body))]
    assert refused_boss == []
    unlimit()
    assert not forbids(_call(lead, world, "admin-notification-rules", "patch", {"changes": []}))


def test_currency_time_zone_and_address_stay_when_a_limited_manager_tries():
    from apps.audit.models import AuditLog
    from apps.makerspaces.models import SubdomainRequest
    from apps.makerspaces.setup_area_application import apply_areas
    from rest_framework.exceptions import PermissionDenied
    world, lead, boss, _unlimit = three("us2-profile")
    body = {"default_currency": "USD", "timezone": "Europe/Berlin", "confirm_reprice": True}
    before = world.space.timezone
    assert forbids(_call(lead, world, "admin-makerspace-profile", "patch", body))
    assert forbids(_call(lead, world, "admin-makerspace-subdomain-request", "post", {"requested_label": "taken"}))
    with pytest.raises(PermissionDenied) as refused:
        apply_areas(world.lead, world.space, {"areas": ["membership"], "configure_areas": []})
    assert refused.value.detail["code"] == "unit_scope_forbids"
    world.space.refresh_from_db()
    assert world.space.timezone == before and not SubdomainRequest.objects.filter(makerspace=world.space).exists()
    assert not AuditLog.objects.filter(makerspace=world.space, actor=world.lead).exists()
    assert lead.get(world.url("admin-makerspace-profile")).status_code == 200
    saved = _call(boss, world, "admin-makerspace-profile", "patch", body)
    assert (saved.status_code, saved.json()["timezone"]) == (200, "Europe/Berlin")


def test_a_destination_is_neither_added_changed_nor_rotated():
    world, lead, boss, _unlimit = three("us2-dest", modules=("notifications",))
    for route, method in (("admin-notification-destination-detail", "put"),
                          ("admin-notification-destination-detail", "delete"),
                          ("admin-notification-destination-rotate-secret", "post")):
        response = _call(lead, world, route, method, {}, destination_id=1)
        assert forbids(response), (route, method, response.status_code)
        assert not forbids(_call(boss, world, route, method, {}, destination_id=1))


@pytest.mark.parametrize("body", [
    {"membership_policy": "open"}, {"membership_dues_amount": "4.00"}, {"referrals_enabled": True},
    {"lapsed_members_cannot_borrow": True}, {"name": "Renamed"},
])
def test_the_space_itself_is_changed_by_whole_space_staff(body):
    world, lead, boss, _unlimit = three("us2-space")
    url = reverse("admin-makerspace", args=[world.space.pk])
    key = next(iter(body))
    before = getattr(world.space, key)
    assert forbids(lead.patch(url, body, format="json"))
    world.space.refresh_from_db()
    assert getattr(world.space, key) == before
    assert not forbids(boss.patch(url, body, format="json"))


def test_borrowing_rules_and_email_wording_belong_to_the_whole_space():
    world, lead, boss, _unlimit = three("us2-rules", modules=("email",))
    loans = _call(lead, world, "admin-return-policy", "patch", {"loan_max_active": 3})
    assert forbids(loans), loans.data
    from apps.integrations.email_templates_registry import REGISTRY
    stream, audience, key = next(item for item in sorted(REGISTRY) if item[0] == "membership")
    parts = {"stream": stream, "audience": audience, "key": key}
    assert forbids(_call(lead, world, "admin-email-template-reset", "post", {}, **parts))
    assert forbids(_call(lead, world, "admin-email-template-detail", "patch", {}, **parts))
    assert lead.get(world.url("admin-email-template-detail", **parts)).status_code == 200
    assert lead.get(world.url("admin-email-templates")).json() == []
    assert boss.get(world.url("admin-email-templates")).json() != []


def test_the_health_page_hides_the_subject_of_the_last_failed_email():
    world, lead, boss, _unlimit = three("us2-health", modules=("email",))
    EmailLog.objects.create(makerspace=world.space, to_email="far@example.test", subject="About Far Person",
                            status=EmailLog.Status.FAILED, stream="membership", error="SMTPException")
    read = lambda client: client.get(world.url("makerspace-integration-health")).json()["email"]["last_failure"]  # noqa: E731
    assert read(lead)["subject"] == "" and read(lead)["error"] == "SMTPException"
    assert read(boss)["subject"] == "About Far Person"


def test_security_settings_say_that_a_limited_manager_cannot_edit():
    world, lead, boss, _unlimit = three("us2-security")
    read = lambda client: client.get(world.url("admin-makerspace-security-settings")).json()["can_edit"]  # noqa: E731
    assert read(lead) is False and read(boss) is True


def test_machine_lists_name_the_units_own_people_only():
    from apps.machines.models import MachineOperator, MachineUsageEntry
    from tests.admin_api.test_member_scope_b15_machines import _lab
    from tests.return_helpers import authenticated_client
    lab = _lab("us2-machines")
    machine = lab.machines[0]
    for person in (lab.near.user, lab.far.user):
        MachineOperator.objects.create(machine=machine, user=person, assigned_by=lab.staff, access_level="operate")
    for source in ("manual", "typed_manual"):
        for person in (lab.near.user, lab.far.user, None):
            MachineUsageEntry.objects.create(machine=machine, member=person, hours=1, source=source)
    lead, boss = authenticated_client(lab.lead), authenticated_client(lab.staff)
    operators = reverse("admin-machine-operators", args=[machine.pk])
    assert lab.far.user.username not in str(lead.get(operators).json())
    assert lab.near.user.username in str(lead.get(operators).json())
    assert lab.far.user.username in str(boss.get(operators).json())
    usage = reverse("admin-machine-usage", args=[machine.pk])
    assert (lead.get(usage).json()["count"], boss.get(usage).json()["count"]) == (4, 6)
    typed = reverse("admin-machine-service-printer-typed-manual-usage", args=[lab.space.pk])
    query = {"machine_type_id": machine.machine_type_id}
    assert (lead.get(typed, query).json()["count"], boss.get(typed, query).json()["count"]) == (2, 3)
    for route in ("admin-machine-type-job-settings", "admin-machine-type-pricing-detail"):
        refused = lead.put(reverse(route, args=[lab.space.pk, machine.machine_type_id]), {}, format="json")
        assert refused.status_code == 403, (route, refused.status_code)
