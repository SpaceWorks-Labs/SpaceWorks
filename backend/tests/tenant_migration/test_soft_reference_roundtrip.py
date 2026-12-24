"""A space whose purges left a QR code and a link behind still moves (B08-r2 F2). Needs PostgreSQL 16."""
import pytest

from apps.boxes.models import QrCode
from apps.makerspaces.models import Makerspace, MemberCard
from apps.notifications.models import Notification
from apps.tenant_migration.materialization import materialize_tenant
from apps.tenant_migration.object_export import capture_tenant_objects
from tests.data_export.portable_helpers import make_space, make_user
from tests.encryption.conftest import enabled_encryption
from tests.tenant_migration.materialization_helpers import portable_import_case
from tests.tenant_migration.object_helpers import memory_objects  # noqa: F401 - fixture

pytestmark = pytest.mark.django_db(transaction=True)
GONE = 987654


def test_codes_and_links_of_deleted_records_do_not_stop_an_import(memory_objects):  # noqa: F811
    def prepare(space, _user, _request):
        for status in ("revoked", "active"):  # two cards deleted: one code was revoked, one was not
            QrCode.objects.create(makerspace=space, target_type="member_card", status=status,
                                  target_id=GONE + (status == "active"))
        Notification.objects.create(makerspace=space, title="Job ready",
                                    url_path=f"/admin/machine-service/requests/{GONE}")

    with enabled_encryption():
        user, source = make_user("soft-reference"), make_space("soft-reference")
        with portable_import_case(source, user, prepare_source=prepare) as case:
            case.decide_walk_in(user)
            capture_tenant_objects(case.root, source, {"private": "versioned", "public_image": "versioned"})
            case.release_non_regenerable_identities()
            result = materialize_tenant(case.root, case.job, case.carried, batch_size=2,
                                        target_identity={"name": "Moved", "slug": "moved-soft-reference"})

    target = Makerspace.objects.get(pk=result.target_makerspace_id)
    codes = QrCode.objects.filter(makerspace=target, target_type="member_card")
    numbers = set(codes.values_list("target_id", flat=True))
    assert codes.count() == len(numbers) == 2 and not numbers & {GONE, GONE + 1}
    assert not MemberCard.objects.filter(pk__in=numbers).exists()
    assert Notification.objects.get(makerspace=target, title="Job ready").url_path == ""
    case.job.refresh_from_db()
    assert case.job.verification_report["deleted_record_references"] == [
        {"record": "boxes.QrCode", "deleted_record": "makerspaces.MemberCard", "count": 2},
        {"record": "notifications.Notification", "deleted_record": "machines.MachineServiceRequest", "count": 1},
    ]
