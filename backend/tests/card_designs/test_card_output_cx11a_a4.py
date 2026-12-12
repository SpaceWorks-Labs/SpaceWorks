"""A4 staff/programme print outputs retain real queued jobs and download audits."""
import pytest
from django.apps import apps

from apps.id_programmes import cards
from tests.events.route_support_cx11a_a4 import audit, exact, off_restore, send
from tests.modules.test_switch_matrix_objects_ev_support import no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import world

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("kind,key", [("staff", "membership"), ("staff", "membership.staff_cards"),
                                    ("programme", "membership"), ("programme", "membership.id_programmes")])
def test_card_pdf_preview_design_and_queued_job_retained_on_off_restored(native, kind, key):
    space, client, foreign, rows = world(native)
    staff = kind == "staff"
    card = rows["staff_card" if staff else "programme_card"]
    if not staff:
        cards.decide(rows["role"].member, rows["programme"], "approve", [card.pk])
    collection = {"makerspace_id": space.pk} if staff else {"pk": rows["programme"].pk}
    design_name = "admin-staff-card-design" if staff else "admin-id-programme-design"
    jobs = "admin-staff-card-jobs" if staff else "admin-id-programme-card-jobs"
    preview_name = "admin-staff-card-job-preview" if staff else "admin-id-programme-card-job-preview"
    download = "admin-staff-card-download" if staff else "admin-id-programme-card-download"
    job_body = {"kind": "bulk_sheet", "card_ids": [card.pk], "paper": "a4"}
    preview_body = {"card_ids": [card.pk], "paper": "a4"}
    design = exact(send(client, design_name, collection, method="get"))
    design_row = apps.get_model("card_designs", "CardDesign").objects.get(pk=design["id"])
    assert design_row.makerspace_id == space.pk
    result = send(client, download, {"pk": card.pk}, method="get")
    exact(result)
    assert result["Content-Type"] == "application/pdf" and result.content.startswith(b"%PDF-")
    download_action = "staff_card.downloaded" if staff else "id_programme.card_downloaded"
    audit(space, download_action, card)
    preview = exact(send(client, preview_name, collection, preview_body))
    assert (preview["total"], preview["sheets"], preview["paper"]) == (1, 1, "a4")
    assert preview["front"].startswith("data:image/png;base64,")
    scope = "staff_cards" if staff else "id_programme"
    assert audit(space, "card_job.previewed", space).meta == {"scope": scope, "count": 1, "shown": 1, "paper": "a4"}
    queued = exact(send(client, jobs, collection, job_body), 201)
    job = apps.get_model("card_designs", "CardJob").objects.get(pk=queued["id"])
    assert (job.scope, job.targets, job.total, job.state) == (scope, [card.pk], 1, "queued")
    audit(space, "card_job.queued", job)
    assert [r["id"] for r in exact(send(client, jobs, collection, method="get"))] == [job.pk]
    calls = [(download, {"pk": card.pk}, {}, "get"), (design_name, collection, {}, "get"),
             (preview_name, collection, preview_body, "post"), (jobs, collection, job_body, "post"),
             (jobs, collection, {}, "get")]
    def outsider():
        # 481/494/524: scoped card/space browser lookups versus fixed native selection.
        for name, args, body, method in calls:
            with no_domain_writes():
                exact(send(foreign, name, args, body, method), 403 if native else 404,
                      "permission_denied" if native else "not_found")
    def restored():
        assert exact(send(client, jobs, collection, job_body))["id"] == job.pk
        assert [r["id"] for r in exact(send(client, jobs, collection, method="get"))] == [job.pk]
        assert exact(send(client, design_name, collection, method="get"))["id"] == design_row.pk
        result = send(client, download, {"pk": card.pk}, method="get")
        exact(result)
        assert result.content.startswith(b"%PDF-")
        audit(space, download_action, card)  # replay download cannot duplicate audit within cooldown
        assert exact(send(client, preview_name, collection, preview_body))["total"] == 1
    off_code = "module_disabled" if key == "membership" else "feature_disabled"
    # Programme resolvers deliberately conceal their module/capability (existing contract).
    off_restore(space, key, [lambda fresh, n=n, a=a, b=b, m=m: send(client, n, a, b, m)
        for n, a, b, m in calls], off=(404, off_code if staff else "not_found"),
        outsider=outsider, restored=restored)
