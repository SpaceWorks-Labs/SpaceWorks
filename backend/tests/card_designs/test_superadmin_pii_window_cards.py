from unittest.mock import Mock

import pytest

from apps.accounts import pii_access
from apps.accounts.models import User
from apps.accounts.pii_presentation import MASK
from apps.card_designs import tokens
from apps.id_programmes import cards
from tests.card_designs.flow_cd_world import pair, rich_world, send

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("route, subject, kind, method", [
    ("admin-member-card-jobs", "space", "email", "post"),
    ("admin-id-programme-card-jobs", "prog", "email", "post"),
    ("admin-staff-card-jobs", "space", "bulk_sheet", "post"),
    ("admin-id-programme-card-download", "pc", None, "get"),
    ("admin-staff-card-download", "sc", None, "get"),
    ("admin-staff-card-print-face", "sc", None, "get"),
    ("admin-member-card-print-face", "mc", None, "get"),
])
def test_staff_card_outputs_require_platform_pii_window(route, subject, kind, method, monkeypatch):
    w = rich_world("job-pii")
    w.job.delete()
    w.space.enabled_features = [*w.space.enabled_features, "membership.card_desk_print"]
    w.space.save(update_fields=["enabled_features"])
    cards.decide(w.sm, w.prog, "approve", [w.pc.pk])
    admin = User.objects.create_superuser("job-pii-root", email="root@example.test", password="strong-password")
    render = Mock(return_value=(b"rendered", "image/png", "card.png"))
    monkeypatch.setattr("apps.card_designs.cards.render", render)
    args = {"makerspace_id" if subject == "space" else "pk": getattr(w, subject).pk}
    body = {"kind": kind} if kind else None
    assert pair(send(admin, route, args, body, method)) == (403, "pii_access_required")
    render.assert_not_called()
    pii_access.open_grant(admin, w.space, "Review the card export for this makerspace")
    assert pair(send(admin, route, args, body, method)) == (201 if kind else 200, None)
    if kind == "bulk_sheet":
        send(admin, "admin-card-job-cancel", {"pk": w.space.card_jobs.get().pk})
    assert pair(send(w.sm, route, args, body, method)) == (201 if kind else 200, None)


def test_staff_verification_masks_name_without_window():
    w = rich_world("verify-pii")
    admin = User.objects.create_superuser("verify-pii-root", email="root@example.test", password="strong-password")
    token = tokens.mint("member_card", w.mc).token
    args = {"token": token}
    masked = send(admin, "admin-card-verification-staff", args, method="get")
    assert pair(masked) == (200, None)
    assert masked.json()["member"]["name"] == MASK
    pii_access.open_grant(admin, w.space, "Review the name on the scanned card")
    visible = send(admin, "admin-card-verification-staff", args, method="get")
    manager = send(w.sm, "admin-card-verification-staff", args, method="get")
    assert pair(visible) == pair(manager) == (200, None)
    assert visible.json()["member"]["name"] == manager.json()["member"]["name"] != MASK
    assert masked["Cache-Control"] == visible["Cache-Control"] == manager["Cache-Control"] == "private, no-store"
