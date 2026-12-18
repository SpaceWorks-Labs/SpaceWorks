"""Loan states shared by the request model, workflows and read projections."""

REQUEST_ISSUED = "issued"
REQUEST_PARTIALLY_RETURNED = "partially_returned"
ACTIVE_LOAN_STATUSES = (REQUEST_ISSUED, REQUEST_PARTIALLY_RETURNED)
