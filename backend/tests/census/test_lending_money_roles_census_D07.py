"""Role cases for the loan, stock, price-drop, report and private-answer staff routes."""
import pytest
from django.urls import reverse
from django.utils import timezone

from apps.operations.models import QrPrintBatch, ReportSchedule, StocktakeSession
from tests.bookings.test_booking_private_answers import _application, _booking
from tests.census.role_case_harness_census_D07 import SPACE_MANAGER, Subject, check_roles
from tests.fixed_roles.helpers import staff_account
from tests.flows.test_d11_writes_g import _open_item
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.rbac_f6_helpers import community_member
from tests.return_helpers import make_issued_request, make_product

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_auth, pytest.mark.area_tenancy]

DESK = frozenset({"space_manager", "inventory_manager", "handover"})  # issue_direct_loan / return_request
STOCK = frozenset({"space_manager", "inventory_manager"})  # edit_inventory / manage_qr
FINANCE_ONLY = {"denied": (403, "finance_required")}


def _space(slug):
    space = live_space("d07-case-" + slug, MODULE_KEYS)
    return space, staff_account(space, f"d07-{slug}-boss", "space_manager")


def _url(name, *args):
    return reverse(name, args=args)


def _due():
    space, _boss = _space("due")
    borrower = community_member(space, "borrower").user
    url = _url("hardware_requests:direct-loan-due", space.pk) + f"?borrower_id={borrower.pk}"
    return Subject(space, "GET", url, 200)


def _loan(slug):
    space, boss = _space(slug)
    return space, make_issued_request(space, boss, [(make_product(space, name="Drill"), 1)])


def _declare_lost():
    # An empty body is judged only after the role and the loan's state (success: test_declare_lost_fx_lending).
    space, loan = _loan("lost")
    return Subject(space, "POST", _url("hardware_requests:request-declare-lost", loan.pk), 400)


def _reminders():
    space, _boss = _space("remind")
    return Subject(space, "POST", _url("hardware_requests:staff-send-reminders", space.pk), 400)


def _drop_list():
    space, _manager, _body = _open_item("d07-case-drop-list")
    return Subject(space, "GET", _url("price-drop-open-items", space.pk), 200)


def _drop_settle():
    space, _manager, body = _open_item("d07-case-drop-settle")
    return Subject(space, "POST", _url("price-drop-open-item-settle", space.pk), 204, body)


def _qr_bulk():
    space, boss = _space("qrbulk")
    batch = QrPrintBatch.objects.create(makerspace=space, title="Shelf", created_by=boss)
    return Subject(space, "POST", _url("qr-print-batch-items-bulk", batch.pk), 400)


def _take_over():
    space, boss = _space("takeover")
    schedule = ReportSchedule.objects.create(
        makerspace=space, report_key="cash-in-hand", cadence="daily", next_run_at=timezone.now(),
        created_by=boss, recipient_emails=["auditor@example.test"], is_active=False)
    return Subject(space, "POST", _url("report-schedule-take-over", schedule.pk), 200,
                   {"recipient_emails": ["auditor@example.test"]})


def _stocktake(slug, starter=None):
    space, boss = _space(slug)
    who = staff_account(space, f"d07-{slug}-starter", starter) if starter else boss
    return space, StocktakeSession.objects.create(makerspace=space, started_by=who)


def _cancel():
    # The person who started it may cancel; of everybody else only a manage_makerspace approver.
    # The starter is an Inventory Manager, so a colleague of that same role is refused below.
    space, session = _stocktake("cancel", starter="inventory_manager")
    return Subject(space, "POST", _url("stocktake-cancel", session.pk), 200, people=((session.started_by, 200, None),))


def _line_delete():
    space, session = _stocktake("line")
    return Subject(space, "DELETE", _url("stocktake-count-line-delete", session.pk, 987654321), 404)


def _private(make):
    def build():
        space, _boss = _space("private")
        _row, url, _action = make(space, community_member(space, "owner").user)
        return Subject(space, "GET", url, 200)
    return build


# A schedule is managed by its creator or the Space Manager; everyone else does not see it.
HIDDEN = {"denied": (404, "not_found")}
CASES = {
    ("direct-loan-due", "GET"): (_due, DESK, {}),
    ("request-declare-lost", "POST"): (_declare_lost, DESK, {}),
    ("staff-send-reminders", "POST"): (_reminders, DESK, {}),
    ("price-drop-open-items", "GET"): (_drop_list, SPACE_MANAGER, {}),
    ("price-drop-open-item-settle", "POST"): (_drop_settle, SPACE_MANAGER, {}),
    ("qr-print-batch-items-bulk", "POST"): (_qr_bulk, STOCK, {}),
    ("report-schedule-take-over", "POST"): (_take_over, SPACE_MANAGER, HIDDEN),
    ("stocktake-cancel", "POST"): (_cancel, SPACE_MANAGER, {}),
    ("stocktake-count-line-delete", "DELETE"): (_line_delete, STOCK, {}),
    ("admin-booking-private-answers", "GET"): (_private(_booking), SPACE_MANAGER, FINANCE_ONLY),
    ("admin-membership-request-private-answers", "GET"): (_private(_application), SPACE_MANAGER, FINANCE_ONLY),
}
LENDING_MONEY_ROLE_CASES = set(CASES)


@pytest.mark.parametrize(("route", "verb"), sorted(CASES))
def test_lending_and_money_route_admits_exactly_its_roles(route, verb):
    build, admitted, options = CASES[route, verb]
    subject = build()
    assert subject.method == verb
    check_roles(route, subject, admitted, **options)
