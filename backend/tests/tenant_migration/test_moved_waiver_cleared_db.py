"""Decision 2368 on PostgreSQL: a member linked to an account here accepts the waiver again before the door lets them in."""
import pytest
from django.utils import timezone

from apps.makerspaces.models import Makerspace, MakerspaceMembership, MakerspaceWaiver
from apps.presence.guard import WaiverAcceptanceRequired, require_active_member
from apps.tenant_migration.materialization import materialize_tenant
from tests.data_export.portable_helpers import make_space, make_user
from tests.encryption.conftest import enabled_encryption
from tests.tenant_migration.materialization_helpers import portable_import_case

pytestmark = pytest.mark.django_db(transaction=True)


def _accepted_member(space, source_user, _request):
    waiver = MakerspaceWaiver.objects.create(makerspace=space, body="Wear goggles.", version="v1")
    MakerspaceMembership.objects.filter(makerspace=space, user=source_user).update(
        status="active", accepted_waiver=waiver, waiver_version_accepted="v1", waiver_accepted_at=timezone.now())


def test_a_linked_member_arrives_without_the_old_acceptance_and_is_asked_again():
    with enabled_encryption():
        source_user = make_user("moved-waiver-source")
        target_user = make_user("moved-waiver-target")
        source = make_space("moved-waiver-source")
        with portable_import_case(source, source_user, prepare_source=_accepted_member) as case:
            case.decide_link(source_user, target_user)
            result = materialize_tenant(case.root, case.job, case.carried, target_identity={"slug": "moved-waiver-target"})
        target = Makerspace.objects.get(pk=result.target_makerspace_id)
        membership = MakerspaceMembership.objects.get(makerspace=target, user=target_user)
        assert membership.accepted_waiver_id is None and membership.waiver_accepted_at is None
        assert membership.waiver_version_accepted in (None, "")
        # The membership itself stays active (backend-reds-2-r2 F1): only the acceptance is asked for again.
        assert membership.status == "active"
        # Materialization leaves the space importing, closed to everyone. Ask the door as publication leaves it.
        target.lifecycle_state = Makerspace.LifecycleState.ACTIVE
        with pytest.raises(WaiverAcceptanceRequired):
            require_active_member(target_user, target)
