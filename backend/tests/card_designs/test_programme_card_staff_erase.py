"""backend-B17 r2 F6: staff erase an imported card that has no account."""
import pytest

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.card_designs import erasure
from apps.id_programmes.models import IdProgrammeCard
from tests.card_designs.flow_cd_world import pair, rich_world, send

pytestmark = pytest.mark.django_db
ROUTE = "admin-id-programme-card-erase"


@pytest.mark.parametrize("state", ["pending", "approved", "rejected", "revoked"])
def test_an_imported_card_is_blanked_and_revoked(monkeypatch, state):
    w = rich_world(f"b17-staff-erase-{state[:3]}")
    monkeypatch.setattr(erasure, "delete", lambda _key: None)
    IdProgrammeCard.objects.filter(pk=w.pc.pk).update(status=state)
    answer = send(w.sm, ROUTE, {"pk": w.pc.pk})
    assert answer.status_code == 200
    card = IdProgrammeCard.objects.get(pk=w.pc.pk)
    assert (card.name, card.email, card.status) == ("", "", "revoked")
    assert AuditLog.objects.get(action="card.holder_erased", meta__card_id=card.pk).actor_id == w.sm.pk


def test_a_linked_card_another_space_and_a_superadmin_without_a_window_are_refused():
    w = rich_world("b17-staff-erase-no")
    args = {"pk": w.pc.pk}
    assert send(w.fsm, ROUTE, args).status_code == 404
    admin = User.objects.create_superuser("b17-erase-root", email="r@example.test", password="pw-long-1")
    assert pair(send(admin, ROUTE, args)) == (403, "pii_access_required")
    IdProgrammeCard.objects.filter(pk=w.pc.pk).update(user=w.mem)
    assert pair(send(w.sm, ROUTE, args)) == (409, "linked_account")
    assert IdProgrammeCard.objects.get(pk=w.pc.pk).name
