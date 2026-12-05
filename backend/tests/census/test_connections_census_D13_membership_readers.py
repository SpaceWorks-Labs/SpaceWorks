"""Other omitted membership-wrapper consumers use the live switch, with exact refusals."""
import pytest
from django.db import connection

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.makerspaces.guards import SurfaceOff
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.switches_census_D13 import world

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_membership, pytest.mark.area_bulk_import]


@pytest.mark.parametrize("upstream", ["membership", "feature:membership.staff_cards"])
def test_staff_card_access_runs_its_membership_wrapper(upstream):
    from apps.card_designs.staff_card_access import space_for
    space = world("d13-staff-card-reader", {"membership"}, features={"membership.staff_cards"})
    actor = User.objects.get(username="d13-settings-root")

    from rest_framework.exceptions import PermissionDenied
    from tests.return_helpers import make_print_manager
    denied_actor = make_print_manager("d13-staff-card-denied", space)  # staff standing, cannot manage staff cards

    def read():
        try:
            found = space_for(actor, space.pk)
            allowed = (200, None, found.pk)
        except SurfaceOff as exc:
            allowed = (exc.status_code, str(exc.detail["code"]), exc.key)
        # 593(1), 673: staff who cannot manage get 403 only AFTER the module/capability gate, which reads the switch
        # inside `deny_local`'s callback: typed 404 off, plain 403 on.
        try:
            space_for(denied_actor, space.pk)
            denied = (200, None)
        except SurfaceOff as exc:
            denied = (exc.status_code, str(exc.detail["code"]), exc.key)
        except PermissionDenied as exc:
            denied = (exc.status_code, str(exc.detail.code))
        return allowed, denied

    feature = upstream.startswith("feature:")
    off = (404, "feature_disabled" if feature else "module_disabled", "membership.staff_cards" if feature else "membership")
    reader_cycle(space, upstream, read, expected_on=((200, None, space.pk), (403, "permission_denied")),
        expected_off=(off, off), readers={("apps/card_designs/staff_card_access.py", "space_for")})


@pytest.mark.parametrize("upstream", ["membership", "feature:membership.import"])
def test_member_import_apply_runs_its_locked_membership_wrapper(upstream):
    from apps.admin_api.bulk_import_members_apply import apply_members
    from apps.makerspaces.models import MembershipImportBatch
    space = world("d13-member-import-reader", {"membership"}, features={"membership.import"})
    actor = User.objects.get(username="d13-settings-root")
    assert connection.get_autocommit() and not connection.in_atomic_block

    def read():
        batches = MembershipImportBatch.objects.filter(makerspace=space).count()
        audits = AuditLog.objects.filter(makerspace=space, action="membership.imported").count()
        try:
            batch, rows = apply_members(actor, space, [], {})
        except SurfaceOff as exc:
            assert connection.get_autocommit() and not connection.in_atomic_block
            assert MembershipImportBatch.objects.filter(makerspace=space).count() == batches
            assert AuditLog.objects.filter(makerspace=space, action="membership.imported").count() == audits
            return (exc.status_code, str(exc.detail["code"]), exc.key)
        assert connection.get_autocommit() and not connection.in_atomic_block
        assert MembershipImportBatch.objects.filter(makerspace=space).count() == batches + 1
        assert AuditLog.objects.filter(makerspace=space, action="membership.imported").count() == audits + 1
        assert batch.counts == {"created": 0, "updated": 0, "skipped": 0, "invited": 0, "record_only": 0}
        assert rows == []
        return (200, None, "applied")

    feature = upstream.startswith("feature:")
    reader_cycle(space, upstream, read, expected_on=(200, None, "applied"),
        expected_off=(404, "feature_disabled" if feature else "module_disabled",
                      "membership.import" if feature else "membership"),
        readers={("apps/admin_api/bulk_import_members_apply.py", "apply_members")})
