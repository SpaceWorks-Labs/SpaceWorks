"""A4 wallet settings: independent tenant admission alternatives and platform core."""
import pytest
from django.apps import apps

from apps.accounts.models import User
from tests.events.route_support_cx11a_a4 import audit, exact, off_restore, send
from tests.l3_local.wallet_material import apple_material, public_fields
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import client_for, rolled_back
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot, world

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["membership", "membership.wallet_passes", "events", "events.wallet_passes"])
def test_space_wallet_patch_keeps_encrypted_material_and_separate_admission_alternatives(native, key):
    space, client, foreign, _ = world(native)
    # Prove each alternative on its own, instead of switching both owners off.
    membership = key.startswith("membership")
    disable(space, "events.wallet_passes" if membership else "membership.wallet_passes")
    material = public_fields(apple_material(pass_type="pass.a4.space"))
    args, name = {"makerspace_id": space.pk}, "admin-wallet-credentials"
    data = exact(send(client, name, args, material, "patch"))
    credential = apps.get_model("card_designs", "MakerspaceWalletCredentials").objects.get(makerspace=space)
    assert data["apple"]["configured"] is True
    assert credential.apple_key_pem.startswith("fernet:") and "BEGIN" not in credential.apple_key_pem
    assert data["apple"]["fingerprint"] == credential.apple_cert_fingerprint
    audit(space, "wallet_pass.credentials_saved", credential)
    for response in (data, exact(send(client, name, args, method="get"))):
        assert "BEGIN" not in str(response) and "private_key" not in str(response)
    def outsider():
        for method in ("get", "patch"):
            with no_domain_writes():
                exact(send(foreign, name, args, material, method), 403 if native else 404,
                      "permission_denied" if native else "not_found")  # 481/494/524
    def restored():
        assert exact(send(client, name, args, method="get"))["apple"]["fingerprint"] == credential.apple_cert_fingerprint
        cleared = exact(send(client, name, args, {"clear_apple": True}, "patch"))
        assert cleared["apple"]["configured"] is False
        audit(space, "wallet_pass.credentials_removed", credential)
        assert exact(send(client, name, args, material, "patch"))["apple"]["configured"] is True
    off = (404, "module_disabled") if key == "membership" else (404, "feature_disabled")
    off_restore(space, key, [lambda fresh: send(client, name, args, material, "patch"),
        lambda fresh: send(client, name, args, method="get")], off=off, outsider=outsider, restored=restored)


@pytest.mark.parametrize("key", ["membership", "events", "membership.wallet_passes", "events.wallet_passes"])
def test_platform_wallet_get_patch_are_core_with_mfa_recent_reauth_and_no_tenant_gate(key):
    space, staff, _, rows = world(False)
    native = client_for(rows["role"].member, space, True)
    root = User.objects.create_user(username="a4-wallet-root", account_kind="platform", role="superadmin",
                                    is_superuser=True, is_staff=True, access_status="active")
    client = client_for(root, space, False)  # enrolled MFA and server-owned recent authentication
    name, material = "admin-platform-wallet-credentials", public_fields(apple_material(pass_type="pass.a4.platform"))
    data = exact(send(client, name, {}, material, "patch"))
    credential = apps.get_model("card_designs", "PlatformWalletCredentials").objects.get(pk=1)
    assert data["apple"]["fingerprint"] == credential.apple_cert_fingerprint
    assert credential.apple_key_pem.startswith("fernet:")
    log = apps.get_model("audit", "AuditLog").objects.get(action="wallet_pass.credentials_saved",
        makerspace__isnull=True, target_id=str(credential.pk))
    assert log.meta == {"scope": "platform", "platform": "apple", "fingerprint": credential.apple_cert_fingerprint}
    def reads():
        response = exact(send(client, name, {}, method="get"))
        assert response["apple"]["fingerprint"] == credential.apple_cert_fingerprint
        assert "BEGIN" not in str(response)
        with no_domain_writes():
            for other in (staff, native):
                exact(send(other, name, {}, method="get"), 403, "permission_denied")
                exact(send(other, name, {}, material, "patch"), 403, "permission_denied")
    def patch():
        with rolled_back():
            assert exact(send(client, name, {}, material, "patch"))["apple"]["configured"] is True
    reads()
    patch()
    before = domain_snapshot()
    field, original = disable(space, key)
    reads()  # platform credentials are core, not a tenant capability (223(l)/494)
    patch()
    assert domain_snapshot() == before
    restore(space, field, original)
    reads()
    patch()
    assert domain_snapshot() == before
