"""What an operator or payer is told about an extra hosting payment and its refund."""
from django.utils.translation import gettext_noop

# A refund of an extra payment that the provider refused after first accepting it: what is true for each side.
REFUND_FAILED_PAYER = gettext_noop("A refund of an extra payment on hosting invoice {number} did not go through, "
                                   "so that money has not been returned yet. Contact the platform operator.")
REFUND_FAILED_OPERATOR = gettext_noop("Platform billing: the refund of an extra payment on hosting invoice "
                                      "{number} failed. Open platform billing and send it again.")
# The provider shows no refund an hour after it was sent: it may still arrive, so nothing is called failed.
REFUND_UNCONFIRMED_PAYER = gettext_noop("The payment provider shows no refund of the extra payment on hosting "
    "invoice {number} so far. It may still arrive. If it does not, contact the platform operator.")
REFUND_UNCONFIRMED_OPERATOR = gettext_noop("Platform billing: the payment provider shows no refund of the extra "
    "payment on hosting invoice {number} so far. It may still arrive. Check the payment at the provider, or "
    "send the same request again from platform billing.")
UNCONFIRMED_LABEL = gettext_noop("refund not confirmed yet")
REFUND_UNREADABLE_PAYER = gettext_noop("The refund of an extra payment on hosting invoice {number} could not be "
    "checked with the payment provider. If the money does not arrive, contact the platform operator.")
REFUND_UNREADABLE_OPERATOR = gettext_noop("Platform billing: the payment provider could not be asked about the "
    "refund of an extra payment on hosting invoice {number} for a day. Check the payment at the provider and the "
    "billing keys.")
REFUND_PARTIAL_PAYER = gettext_noop("Only part of the extra payment on hosting invoice {number} has been refunded "
    "so far. Contact the platform operator about the rest.")
REFUND_PARTIAL_OPERATOR = gettext_noop("Platform billing: part of the extra payment on hosting invoice {number} "
    "was refunded by hand at the payment provider. Refund the rest there.")
PARTIAL_LABEL = gettext_noop("refunded in part")
# With hosting billing off the screen is hidden: the operator is sent to the provider instead.
REFUND_OFF_OPERATOR = gettext_noop("Platform billing: the refund of an extra payment on hosting invoice {number} "
    "is not complete. Hosting billing is switched off, so check or refund this payment in the payment provider's "
    "dashboard.")
REFUND_HELD_OPERATOR = gettext_noop("Platform billing: a space was not deleted as scheduled because an extra payment "
    "on hosting invoice {number} is not settled. Refund it, or delete the space yourself and confirm that you settle "
    "it outside the app.")
HELD_LABEL = gettext_noop("deletion waiting")
REFUND_HELD_OPEN_OPERATOR = gettext_noop("Platform billing: a space was not deleted as scheduled because invoice "
    "{number} is still open and holds a payment with a wrong amount. Record the payment or void the invoice first.")
REFUND_HELD_WAIT_OPERATOR = gettext_noop("Platform billing: a space was not deleted as scheduled because an extra "
    "payment on hosting invoice {number} was refunded only recently and the refund can still fail. Nothing is to be "
    "done; wait until {date}.")
REFUND_HELD_OFF_OPERATOR = gettext_noop("Platform billing: a space was not deleted as scheduled because an extra "
    "payment on hosting invoice {number} is not settled. Hosting billing is switched off, so check or refund it in "
    "the payment provider's dashboard, then delete the space yourself and confirm that you settle it outside the app.")
ARRIVED_LATE_OPERATOR = gettext_noop("Platform billing: a payment for hosting invoice {number} arrived after its "
    "space was deleted. Check it in platform billing and refund what is not owed.")
ARRIVED_LATE_OFF_OPERATOR = gettext_noop("Platform billing: a payment for hosting invoice {number} arrived after its "
    "space was deleted. Hosting billing is switched off, so check or refund it in the payment provider's dashboard.")
ARRIVED_LATE_LABEL = gettext_noop("payment after deletion")
REFUND_MADE = gettext_noop("The refund of an extra payment on hosting invoice {number} has now gone through. "
    "Nothing more is needed.")
# Slot marker: (payer's text, operator's text, subject label). Any other refund slot is a failed refund.
REFUND_WORDING = {
    "refund-unconfirmed": (REFUND_UNCONFIRMED_PAYER, REFUND_UNCONFIRMED_OPERATOR, UNCONFIRMED_LABEL),
    "refund-unreadable": (REFUND_UNREADABLE_PAYER, REFUND_UNREADABLE_OPERATOR, UNCONFIRMED_LABEL),
    "refund-partial": (REFUND_PARTIAL_PAYER, REFUND_PARTIAL_OPERATOR, PARTIAL_LABEL),
    "refund-held": (REFUND_HELD_OPERATOR, REFUND_HELD_OPERATOR, HELD_LABEL),  # operators only
    "refund-held-open": (REFUND_HELD_OPEN_OPERATOR, REFUND_HELD_OPEN_OPERATOR, HELD_LABEL),
    "refund-held-wait": (REFUND_HELD_WAIT_OPERATOR, REFUND_HELD_WAIT_OPERATOR, HELD_LABEL),
    "after-delete": (ARRIVED_LATE_OPERATOR, ARRIVED_LATE_OPERATOR, ARRIVED_LATE_LABEL),
}
# The same news with hosting billing off; a waiting deletion needs no screen.
WHEN_OFF = {"refund-held": REFUND_HELD_OFF_OPERATOR, "refund-held-open": REFUND_HELD_OFF_OPERATOR,
            "refund-held-wait": REFUND_HELD_WAIT_OPERATOR, "after-delete": ARRIVED_LATE_OFF_OPERATOR}
# These reach the operator whatever the invoice's status is; every other refund notice needs a closed one.
ANY_STATUS = frozenset(WHEN_OFF)
