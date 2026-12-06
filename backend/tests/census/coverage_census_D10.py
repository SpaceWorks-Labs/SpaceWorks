"""Reviewed proof adapters, not the inventory: discovery supplies the required set.

A field adapter does not exempt any of its other commands. The independent writer
and GET inventories must ALSO be fully classified before D10 can be discharged.
Unclassified entries are gaps, never automatic exemptions or product-defect xfails.
"""
from tests.census.completion_census_D10 import (
    FIELD_CASES as COMPLETION_FIELDS, WRITER_CASES as COMPLETION_WRITERS, QR_REVOKE,
)

LOANS = "test_loans_census_D10.py::test_every_request_command_from_every_choice"
BOOKINGS = "test_bookings_census_D10.py::test_booking_decision_from_every_model_choice"
EVENTS = "test_events_census_D10.py::test_ordinary_registration_decisions_from_every_choice"
PAYMENTS = "test_payments_census_D10.py::test_batch_reconciliation_from_every_real_payment_state"
CANCEL_PAYMENT = "test_payments_census_D10.py::test_subject_cancellation_changes_only_a_pending_charge_once"
STOCKTAKES = "test_stocktakes_census_D10.py::test_stocktake_operations_from_every_real_state"
JOBS = "test_machine_jobs_census_D10.py::test_machine_job_command_from_every_choice"
# 1290 sweep: reuse the D04 lease compare-and-set proof at round11_ad2_04_census_D04.py:54; backend/apps/card_designs/job_runner.py:51
CARD_JOB_FINISH = "round11_ad2_04_census_D04.py::job_finish"
ORDERS = "test_shop_census_D10.py::test_order_command_from_every_real_status"
CASH = "test_shop_census_D10.py::test_cash_command_from_every_real_status"
BATCHES = "test_qr_transfers_census_D10.py::test_batch_command_from_every_choice"
TRANSFERS = "test_qr_transfers_census_D10.py::test_transfer_service_creates_applied_stock_and_preserves_all_history_states"

FIELD_CASES = {
    **COMPLETION_FIELDS,
    "apps.hardware_requests.models.HardwareRequest.status": LOANS,
    "apps.bookings.models_booking.Booking.status": BOOKINGS,
    "apps.events.models_registration.EventRegistration.status": EVENTS,
    "apps.payments.models_payment.Payment.status": PAYMENTS,
    "apps.operations.models.StocktakeSession.status": STOCKTAKES,
    "apps.operations.models.QrPrintBatch.status": BATCHES,
    "apps.operations.models.StockTransfer.status": TRANSFERS,
    "apps.machines.models_service_requests.MachineServiceRequest.status": JOBS,
    "apps.shop.models_orders.ShopOrder.status": ORDERS,
    "apps.shop.models_pos.ShopCashSession.status": CASH,
}
FIELD_EXEMPTIONS = {
    "apps.audit.models_signing.AuditSigningKeyRotationEvent.state": "Each row is an append-only rotation event; the lifecycle appends another row instead of changing this field.",
    "apps.audit.models_verification_runs.AuditVerificationRunEvent.state": "Each row is an append-only verification event, not a mutable verification-run state.",
    "apps.makerspaces.models_membership_terms.MembershipTermStatusEvent.status": "A term standing event is immutable history; transitions belong to MembershipTerm, which is still required.",
    "apps.payments.models_disputes.PaymentDisputeEvent.status": "A provider dispute event is append-only history; PaymentDispute remains a separate required state machine.",
}

WRITER_CASES = {
    **COMPLETION_WRITERS,
    "apps.card_designs.job_runner._finish": CARD_JOB_FINISH,
    "apps.hardware_requests.request_workflow.accept_request": LOANS,
    "apps.hardware_requests.request_workflow.reject_request": LOANS,
    "apps.hardware_requests.handover_workflow.issue_request": LOANS,
    "apps.hardware_requests.request_lifecycle._close": LOANS,
    "apps.hardware_requests.return_helpers.finalize_return_status": LOANS,
    "apps.bookings.services_bookings.approve_booking": BOOKINGS,
    "apps.bookings.services_bookings.reject_booking": BOOKINGS,
    "apps.bookings.services_transitions._transition": BOOKINGS,
    "apps.bookings.services_restore.restore_booking": "test_bookings_census_D10.py::test_restore_from_every_booking_choice",
    "apps.events.services_registration_state.approve_registration": EVENTS,
    "apps.events.services_registration_state.reject_registration": EVENTS,
    "apps.events.services_registration_state.reaccept_registration": EVENTS,
    "apps.events.services_registration_state.cancel_registration": EVENTS,
    "apps.events.services_registration_state._promote": EVENTS,
    "apps.payments.reconciliation.apply_reconciliation": PAYMENTS,
    "apps.payments.reconciliation.cancel_pending": CANCEL_PAYMENT,
    "apps.operations.services_stocktake_workflow.complete_stocktake": STOCKTAKES,
    "apps.operations.services_stocktake_workflow.approve_stocktake": STOCKTAKES,
    "apps.operations.services_stocktake_workflow.apply_stocktake_adjustments": STOCKTAKES,
    "apps.operations.services_qr_assets.mark_batch_printed": BATCHES,
    "apps.machines.service_workflow_actions.accept": JOBS,
    "apps.machines.service_workflow_actions.reject": JOBS,
    "apps.machines.service_workflow_actions.complete": JOBS,
    "apps.machines.service_workflow_actions.fail": JOBS,
    "apps.machines.service_workflow_cancel.cancel": JOBS,
    "apps.machines.service_workflow_collect.collect": JOBS,
    "apps.machines.service_workflow_collect.mark_uncollected": JOBS,
    "apps.machines.service_workflow_review._enter_queue": JOBS,
    "apps.machines.service_workflow_review.decline_quote": JOBS,
    "apps.machines.service_workflow_review.request_changes": JOBS,
    "apps.machines.service_workflow_review.resubmit": JOBS,
    "apps.machines.service_workflow_review.send_quote": JOBS,
    "apps.machines.service_workflow_start.start": JOBS,
    "apps.shop.services_orders.mark_ready": ORDERS,
    "apps.shop.services_orders.collect": ORDERS,
    "apps.shop.services_orders._close_unpaid": ORDERS,
    "apps.shop.services_orders.cancel_uncollected": ORDERS,
    "apps.shop.services_cash.close_cash": CASH,
    "apps.shop.services_cash._finish": CASH,
}
WRITER_EXEMPTIONS = {
    "apps.payments.providers.razorpay.RazorpayRequestError.__init__": "self.status is the HTTP response status on an exception, not a model state.",
    "apps.payments.event_payouts.attachment_content.ContentError.__init__": "self.status is an HTTP refusal status on a value object, not a persistent model state.",
}
READ_EXEMPTIONS = {
    "health": "Returns one deployment health object, with no collection to paginate.",
    "readiness": "Returns one deployment readiness object, with no collection to paginate.",
    "metrics": "Prometheus text exposition is a metrics document, not a row-list API.",
    "live": "Server-sent events are a streaming protocol, not a finite row-list API.",
}
WRITE_ROUTE_CASES = {
    ("qr-revoke", "POST"): QR_REVOKE,
    ("stocktake-count-lines", "POST"): STOCKTAKES,
    ("stocktake-complete", "POST"): STOCKTAKES,
    ("stocktake-approve", "POST"): STOCKTAKES,
    ("stocktake-apply-adjustments", "POST"): STOCKTAKES,
}
WRITE_ROUTE_EXEMPTIONS = {}
