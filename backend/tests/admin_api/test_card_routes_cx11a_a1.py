"""A1 member-card routes retain real QR, scan and print effects across membership toggles."""
from io import BytesIO

import pytest
from pypdf import PdfReader

from apps.makerspaces import member_card_services as cards
from tests.admin_api.route_helpers_cx11a_a1 import Command, cycle, model, setup

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership]

CASES = (
    ("admin-member-card-issue", "post", "member_card.issued"),
    ("admin-member-card-reissue", "post", "member_card.reissued"),
    ("admin-member-card-revoke", "post", "member_card.revoked"),
    ("admin-member-card-print", "post", "member_card.printed"),
    ("admin-member-cards-sheet", "post", "member_card.printed"),
    ("admin-member-card-resolve", "post", "member_card.scanned"),
    ("admin-member-card-template", "get", ""),
    ("admin-member-card-template", "put", "member_card.template_updated"),
    ("admin-member-cards", "get", ""),
)


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("switch", ["membership", "member_accounts"])
@pytest.mark.parametrize("case", CASES)
def test_member_card_route_refuses_off_before_qr_scan_print_or_template_write(case, switch, native):
    world = setup(native)
    space, actor, _, _, memberships = world
    name, method, audit = case
    commands = []
    for i, membership in enumerate(memberships):
        card = None if name.endswith("-issue") else cards.issue_card(actor, membership, printed_name=f"Retained holder {i}")
        qr = cards.active_qr(card) if card else None
        old_version = card.template_version_at_issue if card else None
        kwargs, body, status = {"makerspace_id": space.pk}, {}, 200
        if name == "admin-member-card-issue":
            kwargs["membership_id"], body, status = membership.pk, {"printed_name": f"Issued holder {i}"}, 201
        elif name in {"admin-member-card-reissue", "admin-member-card-revoke", "admin-member-card-print"}:
            kwargs = {"pk": card.pk}
            if name.endswith("reissue"):
                body = {"reason": "lost"}
            elif name.endswith("revoke"):
                body = {"reason": "revoked", "note": "Desk withdrawal"}
        elif name == "admin-member-cards-sheet":
            body = {"card_ids": [card.pk], "preset": "sheet"}
        elif name == "admin-member-card-resolve":
            body = {"payload": qr.payload}
        elif name == "admin-member-card-template" and method == "put":
            body = {"version": 2 + i, "back_text": f"Retained layout {i}", "include_photo": False}

        def inspect(response, card=card, qr=qr, membership=membership, old_version=old_version, body=body, i=i):
            if name in {"admin-member-card-print", "admin-member-cards-sheet"}:
                assert response["Content-Type"] == "application/pdf"
                assert len(PdfReader(BytesIO(response.content)).pages) == 2
                card.refresh_from_db()
                assert (card.print_count, card.last_printed_at is not None) == (1, True)
            elif name == "admin-member-card-issue":
                saved = model("MemberCard").objects.get(pk=response.data["id"])
                assert (saved.membership_id, saved.printed_name, saved.revoked_at) == (
                    membership.pk, body["printed_name"], None)
                assert model("QrCode", "boxes").objects.filter(target_type="member_card", target_id=saved.pk,
                    makerspace=space, status="active").count() == 1
            elif name == "admin-member-card-reissue":
                card.refresh_from_db()
                qr.refresh_from_db()
                assert (response.data["id"], card.template_version_at_issue, qr.status) == (
                    card.pk, old_version + 1, "revoked")
                assert cards.active_qr(card).pk != qr.pk
                assert model("QrCode", "boxes").objects.filter(target_type="member_card", target_id=card.pk).count() == 2
            elif name == "admin-member-card-revoke":
                card.refresh_from_db()
                qr.refresh_from_db()
                assert (card.is_active, card.printed_name, card.revoked_note, qr.status) == (
                    False, "", "Desk withdrawal", "revoked")
                assert response.data["id"] == card.pk
                assert card.revoked_at is not None
            elif name == "admin-member-card-resolve":
                assert response.data == {"outcome": "ok", "card_id": card.pk, "card_number": card.card_number,
                    "printed_name": card.printed_name, "membership_id": membership.pk,
                    "membership_status": "active", "photo_url": None}
                assert list(model("QrScanEvent", "boxes").objects.filter(qr_code=qr).values_list(
                    "actor_id", "makerspace_id", "context")) == [(actor.pk, space.pk, "member_lookup")]
            elif name == "admin-member-card-template":
                from apps.makerspaces.member_card_templates import template_for
                space.refresh_from_db()
                assert response.data == template_for(space)
                if method == "put":
                    assert (response.data["back_text"], response.data["version"], response.data["include_photo"]) == (
                        body["back_text"], 2 + i, False)
                else:
                    assert response.data["version"] == 1
            else:
                assert response.data["count"] == 2
                assert {row["id"] for row in response.data["results"]} == set(
                    model("MemberCard").objects.filter(makerspace=space).values_list("pk", flat=True))
        commands.append(Command(name, method, kwargs, body, inspect, status, audit))
    cycle(world, native, switch, commands)
