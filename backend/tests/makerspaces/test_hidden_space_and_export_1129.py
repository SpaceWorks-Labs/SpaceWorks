"""CEN-AE defects 2 and 3 (FIX-W5-B, decided 243): a suspended space does not disclose itself, and a refused export writes nothing."""
import uuid
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace
from apps.space_controls.models import SpaceControlState
from apps.tenant_migration.models_source_gate import SourceMigrationGate
from tests.makerspaces.l4_helpers import features_on
from tests.payments.test_reconciliation import builtin_actor
from tests.return_helpers import authenticated_client, make_space
from tests.member_submission import active_member_client

pytestmark = pytest.mark.django_db
MISSING = 987654321


def _lock(space, state):
    """The three locks that make a pk-addressed write answer 423: suspended, manually read-only, and a quiesced source-migration freeze."""
    if state == "suspended":
        Makerspace.objects.filter(pk=space.pk).update(lifecycle_state=Makerspace.LifecycleState.SUSPENDED)
    elif state == "read_only":
        SpaceControlState.objects.create(makerspace=space, read_only_at=timezone.now(),
                                         read_only_source=SpaceControlState.ReadOnlySource.MANUAL)
    else:
        now = timezone.now()
        SourceMigrationGate.objects.create(makerspace=space, state="quiesced", owner_id=uuid.uuid4(),
                                           heartbeat_at=now, lease_expires_at=now + timedelta(hours=1))


def _post(client, space_id):
    return client.post(f"/api/v1/member/makerspaces/{space_id}/volunteer-hours", {}, format="json")


def _staff_post(client, space_id):
    return client.post(f"/api/v1/admin/makerspace/{space_id}/inventory", {}, format="json")


LOCK_CODES = {
    "suspended": "space_suspended",
    "read_only": "space_read_only",
    "frozen": "tenant_migration_quiesced",
}


@pytest.mark.parametrize("state", LOCK_CODES)
def test_a_locked_space_notifies_its_tenant_admin_and_conceals_itself_from_other_callers(state):
    space, other = make_space(f"lock-{state}"), make_space(f"lock-other-{state}")
    features_on(space, "volunteer_credit")
    _, member = active_member_client(space, f"lock-member-{state}")
    staff = authenticated_client(builtin_actor(f"lock-staff-{state}", space, "space_manager"))
    _, outsider = active_member_client(other, f"lock-outsider-{state}")
    _lock(space, state)

    answer = _staff_post(staff, space.pk)
    assert (answer.status_code, answer.json()["code"]) == (423, LOCK_CODES[state]), answer.content

    authenticated_miss = (404, "not_found")
    for client, expected in ((member, authenticated_miss), (outsider, authenticated_miss),
                             (APIClient(), (401, "not_authenticated"))):
        for send in (_post, _staff_post):
            missing = send(client, MISSING)
            answer = send(client, space.pk)
            assert (missing.status_code, missing.json()["code"]) == expected, missing.content
            assert (answer.status_code, answer.json()["code"]) == expected, answer.content
            assert answer.content == missing.content
            assert answer.get("WWW-Authenticate") == missing.get("WWW-Authenticate")


def test_a_refused_admission_export_writes_no_audit_row_in_the_foreign_space():
    home, away = make_space("export-home"), make_space("export-away")
    _, outsider = active_member_client(home, "export-outsider")
    away.enabled_modules = sorted(set(away.enabled_modules or []) | {"membership"})
    away.save(update_fields=["enabled_modules"])
    before = AuditLog.objects.filter(makerspace=away).count()
    foreign = outsider.get(f"/api/v1/member/makerspaces/{away.pk}/admission/export")
    missing = outsider.get(f"/api/v1/member/makerspaces/{MISSING}/admission/export")
    assert foreign.status_code == 200 and foreign.json() == {"requests": []}  # the documented empty answer; nothing ran
    assert missing.status_code == 404
    assert AuditLog.objects.filter(makerspace=away).count() == before


def test_a_member_still_exports_and_the_export_is_audited():
    space = make_space("export-own")
    _, member = active_member_client(space, "export-own-member")
    space.enabled_modules = sorted(set(space.enabled_modules or []) | {"membership"})
    space.save(update_fields=["enabled_modules"])
    response = member.get(f"/api/v1/member/makerspaces/{space.pk}/admission/export")
    assert response.status_code == 200, response.content
    assert AuditLog.objects.filter(makerspace=space, action="membership.application_exported").count() == 1
