"""Loan states shared by the request model, workflows and read projections."""

REQUEST_ISSUED = "issued"
REQUEST_PARTIALLY_RETURNED = "partially_returned"
ACTIVE_LOAN_STATUSES = (REQUEST_ISSUED, REQUEST_PARTIALLY_RETURNED)

# One-time email codes sent to people without an account (loans, returns, donations, the shop). One address gets at
# most this many an hour across every space and route; each route also has its own per-client limit.
CONTACT_CODES_PER_ADDRESS_PER_HOUR = 5
DONATION_CODES_PER_CLIENT = "10/hour"
