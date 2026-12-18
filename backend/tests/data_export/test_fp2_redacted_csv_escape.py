import pytest

from apps.data_export.pii_raw import raw_value
from apps.hardware_requests.models import HardwareRequest
from tests.data_export.portable_helpers import archive_files, csv_rows, make_job, make_space, make_user
from tests.encryption.conftest import enabled_encryption

pytestmark = pytest.mark.django_db(transaction=True)


def test_readable_csv_escapes_names_and_leaves_portable_cells_intact():
    formula_like_name = "=HYPERLINK(...)"
    with enabled_encryption():
        space = make_space("fp2-readable-export")
        member = make_user("fp2-export-member")
        member.display_name = formula_like_name
        member.save(update_fields=["display_name"])
        request = HardwareRequest.objects.create(
            makerspace=space, requester=member, requester_username=member.username,
            requester_name=member.display_name, requested_for=formula_like_name,
        )

        redacted, _, _ = archive_files(make_job(space, member, fidelity="REDACTED"))
        portable, _, _ = archive_files(make_job(space, member, fidelity="PORTABLE"))
        request.refresh_from_db()
        raw_name = raw_value(request, "requester_name")

    readable_row, = csv_rows(redacted, "lending/requests.csv")
    portable_row, = csv_rows(portable, "lending/requests.csv")
    portable_user, = csv_rows(portable, "global/users.csv")

    assert readable_row["requester_name"] == "'" + formula_like_name
    assert readable_row["requested_for"] == "'" + formula_like_name
    assert portable_row["requester_name"] == raw_name
    assert portable_row["requested_for"] == formula_like_name
    assert portable_user["display_name"] == formula_like_name
