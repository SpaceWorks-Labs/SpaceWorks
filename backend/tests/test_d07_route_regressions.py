"""Route-level regressions for the defects exposed by the D07 role census."""
import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models_reauthentication import ReauthenticationSession
from apps.accounts.reauthentication import versions
from apps.accounts.services_device_tokens import issue_device_token_pair
from apps.machines.models import MachineType, ServiceQueue, ServiceRequestFile
from apps.makerspaces.models import MakerspaceMembership
from apps.payments.donations.gates import DONATIONS
from tests.accounts.account_factories import device_grant
from tests.accounts.mfa_helpers import enrolled
from tests.events.checkin_helpers import make_member
from tests.fixed_roles.helpers import staff_account
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.stage4.helpers import bearer_client

pytestmark = [pytest.mark.django_db, pytest.mark.area_auth, pytest.mark.area_tenancy]
MISSING = 2**62


def result(response):
    return response.status_code, (getattr(response, "data", None) or {}).get("code")


@pytest.mark.parametrize("suffix", ["ledger", "ledger/export", "included-hours"])
def test_staff_without_the_route_action_gets_403_and_an_outsider_gets_the_missing_answer(suffix):
    home, away = (live_space(slug, MODULE_KEYS) for slug in ("d07-reg-home", "d07-reg-away"))
    actor = staff_account(home, "d07-local-event-manager", "event_manager")
    local_member, away_member = make_member(home), make_member(away)
    client = bearer_client(actor)

    def endpoint(space_id, user_id):
        path = f"/api/v1/admin/makerspace/{space_id}/"
        return path + (f"members/{user_id}/included-hours" if suffix == "included-hours" else suffix)

    assert result(client.get(endpoint(home.pk, local_member.pk))) == (403, "permission_denied")
    foreign = client.get(endpoint(away.pk, away_member.pk))
    missing = client.get(endpoint(MISSING, MISSING))
    assert result(foreign) == result(missing) == (404, "not_found")
    assert foreign.content == missing.content

    if suffix in {"ledger", "ledger/export"}:
        home.enabled_modules.remove("public_inventory")
        home.save(update_fields=["enabled_modules"])
        assert result(client.get(endpoint(home.pk, local_member.pk))) == (404, "module_disabled")


def test_donation_settings_refuse_staff_without_finance_authority_before_the_feature_gate():
    # CX14, ratified in decision 1239: donation standing is decided before the feature switch.
    space = live_space("d07-reg-donations", MODULE_KEYS, features=[])
    client = bearer_client(staff_account(space, "d07-donation-event-manager", "event_manager"))
    url = f"/api/v1/admin/makerspace/{space.pk}/donations/settings"

    assert result(client.get(url)) == (403, "permission_denied")
    space.enabled_features = [DONATIONS]
    space.save(update_fields=["enabled_features"])
    assert result(client.get(url)) == (403, "permission_denied")


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_legacy_revoke_resolves_the_staff_track_and_conceals_foreign_rows(native):
    home, away = (live_space(slug, MODULE_KEYS) for slug in ("d07-revoke-home", "d07-revoke-away"))
    manager = staff_account(home, "d07-revoker", "space_manager")
    local = staff_account(home, "d07-revoke-local", "inventory_manager")
    foreign = staff_account(away, "d07-revoke-foreign", "inventory_manager")
    local_row = MakerspaceMembership.staff_tracks.get(makerspace=home, user=local)
    foreign_row = MakerspaceMembership.staff_tracks.get(makerspace=away, user=foreign)
    if native:
        grant = device_grant(manager, staff_makerspace_id=home.pk)
        row, _secret = enrolled(manager)  # a native staff grant needs verified MFA
        manager._mfa_verified_version, manager._mfa_method = str(row.version), "totp"
        access, _, family = issue_device_token_pair(manager, grant)
        ReauthenticationSession.objects.create(
            session_id=f"device:{family.pk}", user=manager, surface="member",
            auth_time=timezone.now(), **versions(manager),
        )
        client = APIClient(HTTP_AUTHORIZATION=f"Bearer {access}", HTTP_X_MAKERSPACE_ID=str(home.pk))
    else:
        client = bearer_client(manager, recent=True)

    def revoke(pk):
        return client.delete(f"/api/v1/admin/memberships/{pk}")

    foreign_response, missing_response = revoke(foreign_row.pk), revoke(MISSING)
    expected = (403, "permission_denied") if native else (404, "not_found")
    assert result(foreign_response) == result(missing_response) == expected
    assert foreign_response.content == missing_response.content
    assert result(revoke(local_row.pk)) == (204, None)
    local_row.refresh_from_db()
    foreign_row.refresh_from_db()
    assert (local_row.status, foreign_row.status) == ("revoked", "active")


def test_a_staged_queue_file_is_deletable_only_with_its_machine_type_scope(monkeypatch):
    home = live_space("d07-reg-service-files", MODULE_KEYS)
    away = live_space("d07-reg-away-service-files", MODULE_KEYS)
    covered, other, foreign_type = (MachineType.objects.create(makerspace=space, name=name, slug=name)
                                    for space, name in ((home, "printers"), (home, "lasers"), (away, "remote")))
    actor = staff_account(home, "d07-queue-manager", "machine_manager", machine_types=[covered])
    client = bearer_client(actor)
    deleted_objects = []
    monkeypatch.setattr("apps.machines.service_storage.cleanup_upload", deleted_objects.append)

    def staged(machine_type):
        space = machine_type.makerspace
        queue = ServiceQueue.objects.create(makerspace=space, machine_type=machine_type, name=machine_type.name)
        return ServiceRequestFile.objects.create(
            makerspace=space, queue=queue, owner_user_id=actor.pk, kind=ServiceRequestFile.Kind.ATTACHMENT,
            object_key=f"d07/{machine_type.slug}/staged.pdf",
        )

    def delete(pk):
        return client.delete(f"/api/v1/admin/machine-service/files/{pk}")

    allowed, hidden, foreign = (staged(machine_type) for machine_type in (covered, other, foreign_type))
    missing_response = delete(MISSING)
    for row in (hidden, foreign):
        denied = delete(row.pk)
        assert result(denied) == result(missing_response) == (404, "not_found")
        assert denied.content == missing_response.content
    assert deleted_objects == []
    assert result(delete(allowed.pk)) == (204, None)
    assert deleted_objects == [allowed.object_key]
    assert not ServiceRequestFile.objects.filter(pk=allowed.pk).exists()
    assert ServiceRequestFile.objects.filter(pk=hidden.pk).exists()
    assert ServiceRequestFile.objects.filter(pk=foreign.pk).exists()
