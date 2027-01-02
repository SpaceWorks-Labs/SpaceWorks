"""A space that is archived AND paused: real requests and a job answer as before the /control/ repair, write nothing."""

from unittest.mock import create_autospec
from datetime import timedelta

import pytest
from cryptography.fernet import Fernet
from django.urls import reverse
from django.utils import timezone

import apps.core.lock_order as lock_order
from apps.apiclients.models import ApiClient
from apps.audit.models import AuditLog
from apps.devices.models import AdapterCommand
from apps.events import notice_admission
from apps.events.models import Event
from apps.events.tasks_invites import send_invite_updates_task
from apps.integrations.email_preferences import unsubscribe_token
from apps.inventory.models import Category
from apps.makerspaces import servability
from apps.makerspaces.models import Makerspace, MakerspaceMembership
from apps.notifications.models import NotificationPreference
from apps.space_controls.errors import SpaceSuspended
from tests.apiclients.test_staff_reads_lane_f import issue, read
from tests.devices.adapter_named_mfin import call
from tests.parity_0120.adapter_api.adapter_case import adapter_case
from tests.r2_superadmin_local.helpers import api, manager, member, space, superadmin
from tests.stage4.helpers import bearer_client

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def never_a_repair(monkeypatch):
    """The one thing the /control/ repair added is ``control_repair``; none of these may pass it."""
    seen, real = [], lock_order.require_servable

    def record(*args, **kwargs):
        seen.append(kwargs.get("control_repair", False))
        real(*args, **kwargs)

    monkeypatch.setattr(lock_order, "require_servable", record)
    yield
    assert not any(seen)
    assert not servability.superadmin_admitted()


def _close(makerspace):
    Makerspace.objects.filter(pk=makerspace.pk).update(archived_at=timezone.now(), lifecycle_state="suspended")


def _writes():
    return AuditLog.objects.exclude(action="space_control.superadmin_bypass").count()


def test_a_machine_stop_is_not_handed_to_the_adapter():
    case = adapter_case("closed-stop")
    queued = case["client"].post(reverse("devices:admin-adapter-binding-command", args=[case["binding_id"]]),
                                 {"capability": "control", "command": "pause", "params": {}}, format="json")
    assert queued.status_code == 201, queued.data
    _close(case["space"])
    before = list(AdapterCommand.objects.values()), _writes()

    response = call(case, "devices:device-adapter-command-lease")

    assert (response.status_code, response.data["code"]) == (401, "authentication_failed")
    assert (list(AdapterCommand.objects.values()), _writes()) == before


def test_a_signed_in_member_cannot_leave():
    lab = space("closed-leave")
    lab.enabled_modules = sorted({*lab.enabled_modules, "membership"})
    lab.save(update_fields=["enabled_modules"])
    person = member(lab)
    _close(lab)
    before = list(MakerspaceMembership.objects.values()), _writes()

    response = api(person).post(reverse("member-account-leave", args=[lab.pk]), {"reason": "Moving"}, format="json")

    assert (response.status_code, response.data["code"]) == (404, "not_found")
    assert (list(MakerspaceMembership.objects.values()), _writes()) == before


def test_a_signed_out_unsubscribe_finds_no_space():
    lab = space("closed-unsubscribe")
    person = member(lab)
    _close(lab)
    before = list(NotificationPreference.objects.values()), _writes()

    response = api().post(reverse("notifications:one-click-unsubscribe", args=[unsubscribe_token(lab.pk, person.pk, "events")]),
                          {"List-Unsubscribe": "One-Click"}, format="json")

    assert (response.status_code, response.data["code"]) == (404, "not_found")
    assert (list(NotificationPreference.objects.values()), _writes()) == before


def _create_category(client, space_id, slug):
    return client.post(reverse("admin-categories", args=[space_id]), {"name": slug, "slug": slug}, format="json")


@pytest.mark.parametrize("who", ["superadmin", "staff"])
def test_the_admin_api_answers_the_superadmin_and_the_staff_member_as_for_no_space(who):
    """Decision 1672. Real bearer tokens: force_authenticate would skip the surface rules that conceal.

    Staff: the gate's pause refusal is replayed, the archived space fails route admission (no staff role
    there), so the missing-space answer is used. Superadmin: admitted past the pause, but the space lookup
    in gate_local_space leaves archived spaces out, which is a 404 as well.
    """
    lab = space(f"closed-{who}")
    client = bearer_client(superadmin("closed-root") if who == "superadmin" else manager(lab), recent=True)
    opened = _create_category(client, lab.pk, "before")
    assert opened.status_code == 201, opened.content
    _close(lab)
    # The database holds categories of other spaces too, so the whole list is compared with itself.
    categories = list(Category.objects.order_by("pk").values())
    before = _writes()

    response = _create_category(client, lab.pk, "tools")
    missing = _create_category(client, lab.pk + 1000, "tools")

    assert (response.status_code, response.json()["code"]) == (404, "not_found")
    assert (response.status_code, response.content) == (missing.status_code, missing.content)
    assert list(Category.objects.order_by("pk").values()) == categories and _writes() == before
    created = Category.objects.filter(makerspace=lab, slug__in=["before", "tools"])  # a new space has seeded ones too
    assert list(created.values_list("slug", flat=True)) == ["before"]


def test_an_app_token_with_its_own_scope_is_refused(settings):
    settings.API_CLIENT_AUTH_REQUIRED = False
    settings.APICLIENT_REQUIRE_NONCE = False
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
    lab = space("closed-app")
    lab.enabled_modules = sorted({*lab.enabled_modules, "events"})
    lab.enabled_features = [*lab.enabled_features, "events.api_read"]
    lab.save(update_fields=["enabled_modules", "enabled_features"])
    now = timezone.now()
    event = Event.objects.create(makerspace=lab, title="Private", starts_at=now, ends_at=now + timedelta(hours=1))
    client, secret = issue(lab, scopes=["events:read"])
    _close(lab)
    before = list(ApiClient.objects.values("is_active", "scopes")), _writes()

    response = read(client, secret, f"/api/v1/events/{event.pk}/")

    assert (response.status_code, response.json()["code"]) == (404, "not_found")
    assert (list(ApiClient.objects.values("is_active", "scopes")), _writes()) == before


def test_a_job_is_stopped_before_its_body(monkeypatch):
    lab = space("closed-job")
    now = timezone.now()
    event = Event.objects.create(makerspace=lab, title="Meet", starts_at=now, ends_at=now + timedelta(hours=1),
                                 status=Event.Status.PUBLISHED)
    ran = []
    monkeypatch.setattr(notice_admission, "run_admitted", create_autospec(notice_admission.run_admitted, side_effect=lambda *args: ran.append(1)))
    _close(lab)
    before = list(Event.objects.values()), _writes()

    with pytest.raises(SpaceSuspended):
        send_invite_updates_task(event.pk, event.calendar_sequence)

    assert not ran and (list(Event.objects.values()), _writes()) == before
