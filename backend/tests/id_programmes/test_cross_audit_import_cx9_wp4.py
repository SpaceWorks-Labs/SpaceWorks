"""Programme CSV bounds exercise real browser/native preview and commit handlers."""
import pytest

from apps.id_programmes.models import IdProgrammeCard, IdProgrammeImport
from apps.audit.models import AuditLog
from tests.events.route_support_cx11a_a4 import send
from tests.modules.test_switch_matrix_objects_ev_world import world
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership]


def content(kind, over):
    if kind == "rows":
        return "Name,Email\n" + "".join(f"Holder {i},holder{i}@example.test\n" for i in range(2000 + over))
    if kind == "columns":
        return "Name,Email," + ",".join(f"Extra{i}" for i in range(38 + over)) + "\nHolder,holder@example.test\n"
    if kind == "cell":
        return "Name,Email,Extra\nHolder,holder@example.test," + "界" * (500 + over) + "\n"
    # Non-whitespace padding survives DRF's CharField trimming. Every record still
    # has at most 40 columns and every cell at most 500 characters.
    result = "Name,Email," + ",".join(f"Extra{i}" for i in range(38)) + "\n"
    target, index = 2 * 1024 * 1024 + over, 0
    while target - len(result) > 18500:
        result += f"Holder {index},holder{index}@example.test," + ",".join(["x" * 500] * 35) + "\n"
        index += 1
    prefix = f"Holder {index},holder{index}@example.test,"
    remaining = target - len(result) - len(prefix)
    full, last = divmod(remaining, 501)
    result += prefix + ("x" * 500 + ",") * full + "x" * last
    assert len(result.encode()) == target
    return result


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("kind", ["rows", "columns", "cell", "bytes"])
def test_csv_exact_limit_previews_only_twenty_rows_and_next_value_has_no_writes(native, kind):
    _, client, _, rows = world(native)
    programme = rows["programme"]
    args = {"pk": programme.pk}
    before = (list(IdProgrammeCard.objects.values()), list(IdProgrammeImport.objects.values()), AuditLog.objects.count())
    csv = content(kind, 0)
    with no_domain_writes():
        allowed = send(client, "admin-id-programme-import-preview", args, {"content": csv})
    assert allowed.status_code == 200
    total = len(csv.splitlines()) - 1
    assert (allowed.data["rows_total"], allowed.data["to_create"]) == (total, total)
    assert len(allowed.data["rows"]) == min(20, total)
    assert allowed.data["mapping"] == {"name": 0, "email": 1}
    assert len(allowed.data["headers"]) == (40 if kind in {"columns", "bytes"} else 3 if kind == "cell" else 2)
    if kind == "cell":
        assert allowed.data["rows"] == [["Holder", "holder@example.test", "界" * 500]]
    messages = {"rows": "Import at most 2000 rows at a time.", "columns": "Use at most 40 columns.",
                "cell": "A cell is longer than 500 characters.", "bytes": "Upload a CSV file up to 2 MB."}
    for name in ("admin-id-programme-import-preview", "admin-id-programme-import"):
        body = {"content": content(kind, 1), "mapping": {"name": 0, "email": 1}} if name.endswith("import") else {
            "content": content(kind, 1)}
        with no_domain_writes():
            refused = send(client, name, args, body)
        assert refused.status_code == 400
        assert set(refused.data) == {"file"}
        assert refused.data["file"] == messages[kind]
        assert refused.data["file"].code == "invalid"
    assert (list(IdProgrammeCard.objects.values()), list(IdProgrammeImport.objects.values()), AuditLog.objects.count()) == before


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_dry_run_unicode_import_and_replay_never_link_matching_email_to_an_account(native):
    from apps.accounts.models import User
    from apps.payments.models import Payment
    _, client, _, rows = world(native)
    programme, args = rows["programme"], {"pk": rows["programme"].pk}
    person = User.objects.create_user(username="wp4-csv-person", email="wp4-csv@example.test")
    csv = "Name,Email\nحامل 🛠,wp4-csv@example.test\nDuplicate,WP4-CSV@example.test\n"
    body = {"content": csv, "mapping": {"name": 0, "email": 1}, "dry_run": True}
    before = (list(IdProgrammeCard.objects.values()), list(IdProgrammeImport.objects.values()), AuditLog.objects.count())
    with no_domain_writes():
        dry = send(client, "admin-id-programme-import", args, body)
    assert dry.status_code == 200
    assert dry.data == {"rows_total": 2, "created": 0, "would_create": 1,
                        "skipped": [{"row": 3, "reason": "duplicate_in_file"}], "dry_run": True}
    assert (list(IdProgrammeCard.objects.values()), list(IdProgrammeImport.objects.values()), AuditLog.objects.count()) == before
    body["dry_run"] = False
    created = send(client, "admin-id-programme-import", args, body)
    assert created.status_code == 200
    assert (created.data["created"], created.data["would_create"]) == (1, 1)
    card = IdProgrammeCard.objects.get(programme=programme, source="import")
    assert (card.name, card.user_id, card.status) == ("حامل 🛠", None, "pending")
    replay = send(client, "admin-id-programme-import", args, body)
    assert replay.status_code == 200
    assert replay.data == {"rows_total": 2, "created": 0, "would_create": 0, "dry_run": False,
        "skipped": [{"row": 2, "reason": "already_in_programme"}, {"row": 3, "reason": "already_in_programme"}]}
    assert IdProgrammeCard.objects.filter(programme=programme, source="import").count() == 1
    assert IdProgrammeImport.objects.filter(programme=programme).count() == 2
    assert AuditLog.objects.filter(action="id_programme.cards_imported", target_id=str(programme.pk)).count() == 2
    assert User.objects.filter(pk=person.pk).count() == 1
    assert Payment.objects.count() == 0
