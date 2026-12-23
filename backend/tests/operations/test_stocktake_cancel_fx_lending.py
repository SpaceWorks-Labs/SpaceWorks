"""persona-fx-lending F11: cancel an unapplied stocktake and remove count lines before Complete."""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.operations.models import StocktakeLine
from tests.fixed_roles.helpers import staff_account
from tests.return_helpers import authenticated_client, make_product, make_space

pytestmark = pytest.mark.django_db


def _open_session(slug):
    space = make_space(slug)
    client = authenticated_client(staff_account(space, f"{slug}-manager", "space_manager"))
    session = client.post(reverse("stocktakes", args=[space.pk]), {}, format="json")
    assert session.status_code == 201, session.data
    return space, client, session.data["id"]


def _count(client, session_id, product, quantity=8):
    line = client.post(reverse("stocktake-count-lines", args=[session_id]),
                       {"product_id": product.pk, "counted_quantity": quantity}, format="json")
    assert line.status_code == 201, line.data
    return line.data["id"]


def test_cancel_an_open_session_changes_no_stock():
    space, client, session_id = _open_session("stk-cancel")
    product = make_product(space, "Drill bits")
    before = (product.available_quantity, product.total_quantity)
    _count(client, session_id, product, quantity=1)
    cancelled = client.post(reverse("stocktake-cancel", args=[session_id]), {}, format="json")
    assert cancelled.status_code == 200, cancelled.data
    assert cancelled.data["status"] == "cancelled"
    product.refresh_from_db()
    assert (product.available_quantity, product.total_quantity) == before
    assert AuditLog.objects.filter(action="stocktake.cancelled", target_id=str(session_id)).exists()
    again = client.post(reverse("stocktake-apply-adjustments", args=[session_id]), {}, format="json")
    assert again.status_code == 409


def test_remove_a_line_before_complete_but_not_after():
    space, client, session_id = _open_session("stk-line")
    first, second = make_product(space, "Saw"), make_product(space, "Hammer")
    line_id = _count(client, session_id, first)
    other_id = _count(client, session_id, second)
    removed = client.delete(reverse("stocktake-count-line-delete", args=[session_id, line_id]))
    assert removed.status_code == 204
    assert not StocktakeLine.objects.filter(pk=line_id).exists()
    assert client.post(reverse("stocktake-complete", args=[session_id]), {}, format="json").status_code == 200
    refused = client.delete(reverse("stocktake-count-line-delete", args=[session_id, other_id]))
    assert refused.status_code == 409
    assert StocktakeLine.objects.filter(pk=other_id).exists()
