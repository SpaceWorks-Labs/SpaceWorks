"""CSV inputs and reviewable import records for the D07 controls."""
from uuid import uuid4


PREVIEW = ("admin-member-import-preview", "POST")
APPLY = ("admin-member-import-apply", "POST")
IMPORTED = ("admin-member-imported", "GET")
QUEUE = ("admin-member-import-reviews", "GET")
APPROVE = ("admin-member-import-review-approve", "POST")
REJECT = ("admin-member-import-review-reject", "POST")
CASES = {PREVIEW, APPLY, IMPORTED, QUEUE, APPROVE, REJECT}


def command(case, world):
    # 1290 sweep: send CSV through the real multipart parser and seed the same import lifecycle for list and review controls; backend/apps/admin_api/views_membership_erasure_import.py:62-76,90-131 and bulk_import_members_apply.py:52-91
    email = f"d07-import-{uuid4().hex[:12]}@example.test"
    fields = {"Name": "D07 imported member", "Email": email}
    if case in {PREVIEW, APPLY}:
        from django.core.files.uploadedfile import SimpleUploadedFile

        csv = f"Name,Email\n{fields['Name']},{email}\n".encode("utf-8")
        file = SimpleUploadedFile("members.csv", csv, content_type="text/csv")
        return {}, {"file": file, "record_only_rows": "[2]"}, email

    from apps.admin_api.bulk_import_members_apply import apply_members
    from apps.makerspaces.member_units import create_unit
    from apps.makerspaces.models import ImportedMember

    unit = None if case == IMPORTED else create_unit(world.actor, world.space, name="D07 import review")
    batch, results = apply_members(world.actor, world.space, [fields], {"name": "Name", "email": "Email"},
                                   record_only_rows=[2], file_name="members.csv", unit_id=unit.pk if unit else None,
                                   verify=unit is not None)
    assert [(row["email"], row["action"], row["status"]) for row in results] == [(email, "create", "record_only")]
    imported = ImportedMember.objects.get(batch=batch, makerspace=world.space)
    bindings = {"imported_id": imported.pk} if case in {APPROVE, REJECT} else {}
    return bindings, None, (imported.pk, unit.pk if unit else None)


def assert_control(case, response, witness):
    # 1290 sweep: prove the CSV row or the exact pending review was processed; backend/apps/admin_api/views_membership_erasure_import.py:90-131 and views_member_unit_links.py:130-161
    data = response.data
    if case in {PREVIEW, APPLY}:
        row, = data["rows"]
        assert (row["row"], row["action"]) == (2, "create")
        if case == PREVIEW:
            assert data["total_rows"] == 1 and row["data"]["email"] == witness
        else:
            assert (row["email"], row["status"], data["counts"]["created"]) == (witness, "record_only", 1)
    else:
        imported_id, unit_id = witness
        if case == IMPORTED:
            assert (imported_id, "record_only") in {(row["id"], row["status"]) for row in data["results"]}
        elif case == QUEUE:
            assert (imported_id, unit_id, "pending") in {
                (row["id"], row["unit_id"], row["review_status"]) for row in data["results"]}
        else:
            # Approving a new address invites it; rejecting invites nobody.
            assert data == {"id": imported_id, "review_status": "approved" if case == APPROVE else "rejected",
                            "invited": case == APPROVE}
