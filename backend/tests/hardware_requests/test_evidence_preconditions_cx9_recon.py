"""CX9 C6 cells 29 (guest_handover) and 43 (lending): handover Hard Rules per evidence-consuming entrypoint.

Population (drift-guarded): every function under backend/apps that calls
``evidence.consumption.mark_consumed`` is a consuming workflow, and every caller of one (through the
workflow barrels) is an entrypoint. ``evidence_preconditions_map_cx9_recon`` maps each consumer to its
Hard Rule cases and proofs; existing exact proofs are cited (and checked to still assert their oracle),
the gaps are proved below: a missing upload, a missing tool or a blank remark refuses with the exact
status/code and leaves every domain row (request, stock, scans, evidence consumption, receipts,
audit, notifications) unchanged.
"""
import pytest
from django.urls import reverse

from apps.boxes.models import QrCode
from apps.evidence.models import EvidencePhoto
from apps.hardware_requests.direct_loan_workflow import issue_direct_loan
from apps.hardware_requests.self_checkout_workflow import checkout_tool
from tests.census.cited_proofs_cx9_recon import assert_cited
from tests.census.creator_sites_census_D01 import scan
from tests.hardware_requests import evidence_preconditions_map_cx9_recon as pinned
from tests.hardware_requests.handout_support_cx11b_g4 import handout_world
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.operations.route_support_cx11b_g4 import send, snapshot as domain_snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_guest_handover, pytest.mark.area_lending]
NATIVE = pytest.mark.parametrize("native", [False, True], ids=["web", "native"])


def _consumers_and_callers():
    _, calls, _ = scan()
    found = {}
    for module, qual in calls[("apps.evidence.consumption", "mark_consumed")]:
        callers = set(calls.get((module, qual), ()))
        for barrel in pinned.BARRELS:
            callers |= calls.get((barrel, qual), set())
        found[f"{module.removeprefix('apps.')}::{qual}"] = {
            f"{m.removeprefix('apps.')}::{q}" for m, q in callers if (m, q) != (module, qual)}
    return found


def snapshot():
    from apps.notifications.models import Notification
    return domain_snapshot(), list(Notification.objects.order_by("pk").values())


def test_every_evidence_consumer_and_entrypoint_is_classified():
    found = _consumers_and_callers()
    assert set(found) == set(pinned.CONSUMERS) | set(pinned.OTHER_CONSUMERS), (
        "A new/removed evidence consumer: classify its Hard Rule cases in evidence_preconditions_map_cx9_recon")
    callers = {caller for consumer, names in found.items() if consumer in pinned.CONSUMERS for caller in names}
    assert callers == set(pinned.ENTRYPOINTS), "A new/removed handover entrypoint must be classified"
    for caller, (consumer, _transport) in pinned.ENTRYPOINTS.items():
        assert caller in found[consumer], f"{caller} no longer reaches {consumer}"


def test_every_consumer_rule_has_a_live_exact_proof():
    here = {name for name in globals() if name.startswith("test_")}
    for consumer, rules in pinned.CONSUMERS.items():
        assert "success_once" in rules and len(rules) >= 2, consumer
        for rule, proofs in rules.items():
            assert proofs, (consumer, rule)
            for citation, oracles in proofs:
                if citation.startswith("here::"):
                    assert citation.removeprefix("here::") in here, citation
                else:
                    assert_cited(citation, *oracles)


def _direct_body(space, actor, product, photo, **changes):
    body = {"borrower_id": actor.pk, "evidence_id": photo.pk, "remark": "Issued complete",
            "items": [{"product_id": product.pk, "quantity": 2}]}
    body.update(changes)
    return body


def _not_uploaded(monkeypatch):
    monkeypatch.setattr("apps.evidence.storage.finalize_upload", lambda *args: None)


@NATIVE
def test_direct_handout_without_an_uploaded_photo_moves_nothing(native, monkeypatch):
    space, client, actor, product, issue, _ = handout_world(native, monkeypatch)
    _not_uploaded(monkeypatch)
    before = snapshot()
    response = send(client, "POST", reverse("hardware_requests:direct-loans", kwargs={"makerspace_id": space.pk}),
                    _direct_body(space, actor, product, issue))
    assert response_pair(response) == (409, "evidence_not_uploaded")
    assert snapshot() == before
    issue.refresh_from_db()
    assert issue.consumption_state != EvidencePhoto.ConsumptionState.CONSUMED


@NATIVE
def test_direct_handout_without_a_selected_tool_moves_nothing(native, monkeypatch):
    space, client, actor, product, issue, _ = handout_world(native, monkeypatch)
    before = snapshot()
    response = send(client, "POST", reverse("hardware_requests:direct-loans", kwargs={"makerspace_id": space.pk}),
                    _direct_body(space, actor, product, issue, items=[]))
    assert response.status_code == 400
    # Decision 509: a serializer refusal stays DRF-shaped (here the object-level list).
    assert response.data == {"non_field_errors": ["Provide qr_payloads, items, or a container."]}
    assert snapshot() == before


def _direct_loan(space, actor, product, issue):
    return issue_direct_loan(space, actor, borrower=actor, evidence_id=issue.pk, remark="Issued complete",
                             qr_payloads=[], items=[{"product_id": product.pk, "quantity": 2}])


def _direct_return_body(loan, photo, notes="All parts returned"):
    return {"evidence_id": photo.pk, "notes": notes,
            "resolutions": [{"item_id": loan.request.items.get().pk, "returned": 2}]}


@NATIVE
@pytest.mark.parametrize("notes", ["", "   ", "\t\n"])
def test_direct_return_blank_notes_is_field_keyed_and_moves_nothing(native, notes, monkeypatch):
    space, client, actor, product, issue, returned = handout_world(native, monkeypatch)
    loan = _direct_loan(space, actor, product, issue)
    before = snapshot()
    response = send(client, "POST", reverse("hardware_requests:direct-loan-return", kwargs={"pk": loan.pk}),
                    _direct_return_body(loan, returned, notes))
    assert response.status_code == 400
    assert response.data == {"notes": ["This field may not be blank."]}  # decision 509: field-keyed
    assert snapshot() == before


@NATIVE
def test_direct_return_without_an_uploaded_photo_moves_nothing(native, monkeypatch):
    space, client, actor, product, issue, returned = handout_world(native, monkeypatch)
    loan = _direct_loan(space, actor, product, issue)
    _not_uploaded(monkeypatch)
    before = snapshot()
    response = send(client, "POST", reverse("hardware_requests:direct-loan-return", kwargs={"pk": loan.pk}),
                    _direct_return_body(loan, returned))
    assert response_pair(response) == (409, "evidence_not_uploaded")
    assert snapshot() == before
    returned.refresh_from_db()
    assert returned.consumption_state != EvidencePhoto.ConsumptionState.CONSUMED


def _tool(space, product):
    return QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)


@NATIVE
def test_self_checkout_without_an_uploaded_photo_moves_nothing(native, monkeypatch):
    space, client, actor, product, issue, _ = handout_world(native, monkeypatch)
    qr = _tool(space, product)
    _not_uploaded(monkeypatch)
    before = snapshot()
    response = send(client, "POST", reverse("hardware_requests:public-tool-checkout", kwargs={"makerspace_slug": space.slug}),
                    {"payload": qr.payload, "evidence_id": issue.pk, "remark": "Taking it"})
    assert response_pair(response) == (409, "evidence_not_uploaded")
    assert snapshot() == before


@NATIVE
@pytest.mark.parametrize("remark", ["", "   "])
def test_self_checkout_return_blank_remark_is_field_keyed_and_moves_nothing(native, remark, monkeypatch):
    space, client, actor, product, issue, returned = handout_world(native, monkeypatch)
    qr = _tool(space, product)
    checkout_tool(space, actor, qr.payload, evidence_id=issue.pk)
    before = snapshot()
    response = send(client, "POST", reverse("hardware_requests:public-tool-return", kwargs={"makerspace_slug": space.slug}),
                    {"payload": qr.payload, "evidence_id": returned.pk, "remark": remark})
    assert response.status_code == 400
    assert response.data == {"remark": ["This field may not be blank."]}
    assert snapshot() == before


def test_triage_with_a_photo_that_was_never_uploaded_moves_nothing(monkeypatch):
    from tests.return_helpers import authenticated_client, make_member, make_product, make_space
    from tests.test_problem_report_triage import _payload, _returned_report, _triage_url
    space = make_space("cx9-recon-triage-photo")
    manager = make_member("cx9-recon-triage-manager", space)
    report, item = _returned_report(space, make_product(space, total_quantity=1, available_quantity=1))
    photo = EvidencePhoto.objects.create(makerspace=space, evidence_type=EvidencePhoto.EvidenceType.RETURN,
                                         object_key=f"evidence/{space.pk}/return/never", uploaded_by=manager)
    _not_uploaded(monkeypatch)
    before = snapshot()
    response = authenticated_client(manager).post(
        _triage_url(space, report), {**_payload("damaged", item), "evidence_id": photo.pk}, format="json")
    assert response_pair(response) == (409, "evidence_not_uploaded")
    assert snapshot() == before
    report.refresh_from_db()
    assert report.resolved_at is None
