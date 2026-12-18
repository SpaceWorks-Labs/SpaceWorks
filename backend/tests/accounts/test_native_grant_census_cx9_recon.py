"""CX9 C6 cell 162 (mobile): native device grants against every staff tenant route.

Population (enumerated LIVE, so a new route is covered automatically): every resolver route under
``/api/v1/admin/makerspace/<makerspace_id>/`` whose only path argument is the space and whose view
answers GET. For each:
* a STAFF grant fixed to the home space, aimed at the second space where the same person also
  holds staff authority (path and header both retargeted), is refused ``403 permission_denied``;
* a MEMBER grant (no staff tenant) aimed at the person's home staff route is refused exactly.
The grant kinds are the model's own ``DeviceGrant.Authority`` choices (drift guard). Platform-account
refusal, MFA floor, member forging staff context and token rotation/ownership are cited proofs.
Retired certification tombstones independently require 410 certifications_retired
before authentication (decision 319 addendum); they confer no native access.
"""
from functools import lru_cache

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import DeviceGrant
from apps.accounts.services_device_tokens import issue_device_token_pair
from tests.accounts.account_factories import device_grant, grant_staff_role, make_staff
from tests.census.cited_proofs_cx9_recon import assert_cited
from tests.census.routes_cx9_recon import routes
from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import client_for, response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_mobile]
KINDS = {"member": "member-grant refusal on staff routes (here)", "staff": "fixed-tenant census (here)",
         "event": "one-event programme routes only (cited)"}
CITED = (
    ("tests/accounts/test_cross_audit_native_context_cx9_wp4.py::test_second_local_staff_track_cannot_retarget_fixed_native_grant", ('"permission_denied"',)),
    ("tests/accounts/test_native_staff_surface_m1a.py::test_staff_path_requires_fixed_tenant_and_live_membership", ()),
    ("tests/accounts/test_native_staff_surface_m1a.py::test_member_grant_cannot_forge_staff_context", ()),
    ("tests/accounts/test_native_staff_surface_m1a.py::test_password_mfa_preserves_staff_provenance_and_attestation_metadata", ()),
    ("tests/accounts/test_native_staff_surface_m1a.py::test_staff_authority_and_credential_snapshot_survive_refresh", ()),
    ("tests/accounts/test_native_org_ceiling_m1a.py::test_organization_reports_are_unreachable_for_native_sessions", ()),
    ("tests/accounts/test_native_rotation_m1e.py::test_unregistered_digest_is_rejected", ()),
    ("tests/accounts/test_native_readiness_security_m1e.py::test_no_raw_or_encrypted_credential_appears_anywhere_in_readiness_json", ()),
)


@lru_cache(maxsize=1)
def _route_views():
    return {name: view for name, converters, view, text in routes()
            if "get" in view.http_method_names and callable(getattr(view, "get", None))
            and set(converters) == {"makerspace_id"} and "admin/makerspace/<int:makerspace_id>" in text}


def _space_routes():
    return sorted(_route_views())


def _expected(name):
    from apps.machines.retired import RetiredCertificationView
    if issubclass(_route_views()[name], RetiredCertificationView):
        # Decision 319 addendum: tombstones answer 410 before authentication.
        return 410, "certifications_retired"
    return 403, "permission_denied"


def test_grant_kinds_are_classified_and_cited():
    assert set(DeviceGrant.Authority.values) == set(KINDS), "A new native grant kind needs its route census"
    for citation, oracles in CITED:
        assert_cited(citation, *oracles)


def test_a_fixed_staff_grant_is_refused_on_every_other_space_route():
    home, away = live_space("recon-native-home", MODULE_KEYS), live_space("recon-native-away", MODULE_KEYS)
    person = make_staff(home, username="recon-native-manager", access_status="active")
    grant_staff_role(person, away)
    client = client_for(person, home, True)
    routes = _space_routes()
    assert len(routes) > 50, "the staff tenant route population collapsed"
    client._credentials["HTTP_X_MAKERSPACE_ID"] = str(away.pk)
    misses = []
    for name in routes:
        audits = domain_audit_count()
        with no_domain_writes(route_name=name.rsplit(":", 1)[-1]):
            response = client.get(reverse(name, kwargs={"makerspace_id": away.pk}))
        if response_pair(response) != _expected(name) or domain_audit_count() != audits:
            misses.append((name, response.status_code, getattr(response, "data", None) and response_pair(response)[1]))
    assert misses == [], misses
    grant = DeviceGrant.objects.get(user=person)
    assert (grant.authority, grant.staff_makerspace_id, grant.status) == ("staff", home.pk, "active")


def test_a_member_grant_is_refused_on_every_staff_route_of_its_own_space():
    home = live_space("recon-native-member-home", MODULE_KEYS)
    person = make_staff(home, username="recon-native-member-grant", access_status="active")
    access, _refresh, _family = issue_device_token_pair(person, device_grant(person))
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}", HTTP_X_MAKERSPACE_ID=str(home.pk))
    misses = []
    for name in _space_routes():
        audits = domain_audit_count()
        with no_domain_writes(route_name=name.rsplit(":", 1)[-1]):
            response = client.get(reverse(name, kwargs={"makerspace_id": home.pk}))
        if response_pair(response) != _expected(name) or domain_audit_count() != audits:
            misses.append((name, response.status_code, response_pair(response)[1]))
    assert misses == [], misses


MEMBER_GRANT_REFUSAL = (403, "permission_denied")
