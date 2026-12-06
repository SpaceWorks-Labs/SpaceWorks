"""D07 regressions for object concealment and nullable partial-update responses."""

import pytest
from django.urls import reverse

from apps.card_designs.models import CardDesign
from apps.procurement.models import ToBuyItem
from tests.accounts.account_factories import make_staff
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import client_for
from tests.return_helpers import make_product
from tests.stage4.helpers import bearer_client
from tests.test_problem_report_triage import _returned_report


pytestmark = pytest.mark.django_db
MISSING_PK = 987654321


@pytest.fixture
def problem_report():
    space = live_space("d07-triage-target", MODULE_KEYS)
    report, _item = _returned_report(space, make_product(space))
    return report


def _triage(client, space_id, report_id):
    return client.post(reverse("problem-report-triage", args=[space_id, report_id]),
                       {"outcome": "no_issue"}, format="json")


@pytest.mark.area_reports
@pytest.mark.parametrize("role", ["space_manager", "event_manager"])
def test_triage_conceals_foreign_reports_like_missing_reports(problem_report, role):
    away = live_space("d07-triage-away", MODULE_KEYS)
    client = bearer_client(make_staff(away, username="d07-triage-outsider", role_slug=role))

    for space_id in (away.pk, problem_report.makerspace_id):
        foreign = _triage(client, space_id, problem_report.pk)
        missing = _triage(client, space_id, MISSING_PK)

        # 593: in its own space the event manager has standing but not EDIT_INVENTORY, so the gate answers 403 before
        # any report is read -- identically for a foreign and a missing pk. Elsewhere it has no standing: 404.
        if space_id == away.pk and role == "event_manager":
            expected = (403, {"detail": "You do not have permission to perform this action.", "code": "permission_denied"})
        else:
            expected = (404, {"detail": "Not found.", "code": "not_found"})
        assert (foreign.status_code, foreign.json()) == expected
        assert (missing.status_code, missing.content, missing["Content-Type"]) == (
            foreign.status_code, foreign.content, "application/json",
        )
        assert foreign["Content-Type"] == missing["Content-Type"]


@pytest.mark.area_reports
def test_triage_refuses_local_staff_without_edit_inventory(problem_report):
    actor = make_staff(problem_report.makerspace, username="d07-triage-local", role_slug="event_manager")
    response = _triage(bearer_client(actor), problem_report.makerspace_id, problem_report.pk)

    assert (response.status_code, response.json()) == (403, {
        "detail": "You do not have permission to perform this action.", "code": "permission_denied",
    })


@pytest.mark.area_mobile
def test_native_font_file_conceals_foreign_designs_like_missing_designs():
    space = live_space("d07-font-target", MODULE_KEYS)
    away = live_space("d07-font-away", MODULE_KEYS)
    design = CardDesign.objects.create(makerspace=space, domain=CardDesign.Domain.MEMBER_CARDS, document={})
    client = client_for(make_staff(away, username="d07-font-outsider"), away, native=True)

    foreign = client.get(reverse("admin-card-design-font-file", args=[design.pk, "inter", 400]))
    missing = client.get(reverse("admin-card-design-font-file", args=[MISSING_PK, "inter", 400]))

    assert (foreign.status_code, foreign.json()) == (403, {
        "detail": "A staff role in this makerspace is required.", "code": "permission_denied",
    })
    assert (missing.status_code, missing.content, missing["Content-Type"]) == (
        403, foreign.content, "application/json",
    )
    assert foreign["Content-Type"] == missing["Content-Type"]


@pytest.mark.area_inventory
def test_to_buy_patch_returns_null_display_fields():
    space = live_space("d07-to-buy", MODULE_KEYS)
    client = bearer_client(make_staff(space, username="d07-to-buy-manager"))
    item = ToBuyItem.objects.create(makerspace=space, kind=ToBuyItem.Kind.HARDWARE, name="Bench vise",
                                   machine_type=None, purchaser=None, created_by=None)

    response = client.patch(reverse("procurement:to-buy-detail", args=[item.pk]),
                            {"name": "Replacement bench vise"}, format="json")

    data = response.json()
    assert (response.status_code, data.get("code")) == (200, None)
    assert data["name"] == "Replacement bench vise"
    assert data["machine_type_name"] is None
    assert data["purchaser_username"] is None
    assert data["created_by_username"] is None
