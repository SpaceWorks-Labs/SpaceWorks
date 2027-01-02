"""Exact deadlines for reusable hosting links and incomplete confirmations."""
from datetime import timedelta
from unittest.mock import Mock

from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_world import seed_world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def cap(invoke, case, patch):
    from tests.hosting_requests.helpers import invited_row, public_row

    world, end = seed_world(case.now), case.bounds[1]
    address = "census@example.test"
    peers = [public_row(applicant_email=f"census+{index}@example.test")[0] for index in range(2)]
    # An invitation is staff's own row and never counts against the public cap, before or after its deadline.
    sent, _ = invited_row(makerspace=world.space, status="invited", applicant_email=address,
                          invited_by=world.actor, invite_expires_at=end)
    for at in (end - EDGE, end, end + EDGE):
        freeze(patch, at)
        assert invoke(address) is True
    near, _ = public_row(status="pending_verification", applicant_email=address, verification_expires_at=end)
    for at, room in ((end - EDGE, False), (end, True), (end + EDGE, True)):
        freeze(patch, at)
        assert invoke(address) is room
    for row in [sent, near, *peers]:
        row.delete()


def open_invitation(invoke, case, patch):
    from tests.hosting_requests.helpers import invited_row

    world, end = seed_world(case.now), case.bounds[1]
    address = "census@example.test"
    for status, deadlines in (
        ("invited", {"invite_expires_at": end}),
        ("pending_verification", {"invite_expires_at": end + EDGE, "verification_expires_at": end}),
    ):
        row, _ = invited_row(makerspace=world.space, status=status, applicant_email=address, invited_by=world.actor,
                             **deadlines)
        for at, expected in ((end - EDGE, row.pk), (end, None), (end + EDGE, None)):
            freeze(patch, at)
            found = invoke(world.actor, "makerspace", world.space.pk, None, address)
            assert getattr(found, "pk", None) == expected
            assert invoke(world.actor, "makerspace", world.space.pk + 1, None, address) is None
        row.delete()


def recovery(invoke, case, patch):
    from apps.hosting_requests import notifications, tokens
    from tests.hosting_requests.helpers import public_row

    end = case.bounds[1]
    verify = Mock()
    patch.setattr(notifications, "schedule_verify", verify)
    days = timedelta(days=7)
    for origin, expires, accepted in ((end - timedelta(days=2), end, (False, True, True)),
                                      (end - timedelta(days=9), end - days, (True, False, False))):
        for at, rotated in zip((end - EDGE, end, end + EDGE), accepted, strict=True):
            freeze(patch, origin)
            row, raw = public_row("pending_verification", verification_expires_at=expires)
            original = row.access_token_digest
            freeze(patch, at)
            verify.reset_mock()
            assert invoke(raw) is None
            row.refresh_from_db()
            if rotated:
                assert verify.call_count == 1 and verify.call_args.args[0].pk == row.pk
                assert row.access_token_digest == tokens.digest(verify.call_args.args[1]) != original
                assert row.verification_expires_at == at + timedelta(hours=48)
            else:
                verify.assert_not_called()
                assert (row.access_token_digest, row.verification_expires_at) == (original, expires)


def admin_resend(invoke, case, patch):
    from django.conf import settings

    from apps.hosting_requests import notifications, tokens, workflow
    from tests.hosting_requests.conftest import MANAGED_SUFFIX
    from tests.hosting_requests.helpers import public_row, superadmin

    patch.setattr(settings, "PLATFORM_DOMAIN_SUFFIX", MANAGED_SUFFIX)
    end = case.bounds[1]
    lifetime = timedelta(hours=48)
    requested_at = end - lifetime
    note = "Please clarify the workshop location."
    actor = superadmin(f"d04-hosting-resend-{case.name}")
    for status, sender in (("pending_verification", "schedule_verify"), ("changes_requested", "schedule_changes_requested")):
        send = Mock()
        patch.setattr(notifications, sender, send)
        for at in (end - EDGE, end, end + EDGE):
            freeze(patch, requested_at)
            if status == "changes_requested":
                row, _ = public_row()
                row = workflow.request_changes(actor, row.pk, note)
            else:
                row, _ = public_row(status, verification_expires_at=end)
            original = row.access_token_digest
            assert row.verification_expires_at == end
            freeze(patch, at)
            send.reset_mock()
            assert invoke(actor, row.pk).pk == row.pk
            row.refresh_from_db()
            assert send.call_count == 1 and send.call_args.args[0].pk == row.pk
            assert row.access_token_digest == tokens.digest(send.call_args.args[1]) != original
            assert (row.status, row.verification_expires_at) == (status, at + lifetime)
            if status == "changes_requested":
                assert (row.changes_note, row.changes_requested_at) == (note, requested_at)


def quick_repeat(invoke, case, patch):
    import pytest

    from apps.audit.models import AuditLog
    from apps.hosting_requests.exceptions import HostingRequestConflict
    from tests.hosting_requests.helpers import public_row

    end = case.bounds[1]
    row, _ = public_row("pending_verification", applicant_email="d04-quick-repeat@example.test")
    # The model default holds the real ``timezone.now``, which a patched clock does not reach: give the instant.
    AuditLog.objects.create(action="hosting_request.link_resent", target_type=row._meta.label_lower, target_id=str(row.pk),
                            created_at=end - timedelta(seconds=60))
    for at, refused in ((end - EDGE, True), (end, False), (end + EDGE, False)):
        freeze(patch, at)
        if refused:
            with pytest.raises(HostingRequestConflict):
                invoke(row)
        else:
            assert invoke(row) is None


CASES = {
    key(module, operation): callable_case(key(module, operation), exercise)
    for module, operation, exercise in (
        ("hosting_requests.open_cap", "under_open_cap", cap),
        ("hosting_requests.open_cap", "find_open_invitation", open_invitation),
        ("hosting_requests.verification", "resend_expired_confirmation", recovery),
        ("hosting_requests.verification", "refuse_quick_repeat", quick_repeat),
        ("hosting_requests.workflow", "resend_link", admin_resend),
    )
}
DATABASE_CASES = set(CASES)
