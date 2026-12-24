"""Shared makerspace defaults and registry keys."""

# April is the default for both reporting periods and tax document numbering.
DEFAULT_FINANCIAL_YEAR_START_MONTH = 4
MEMBER_ACTIVITY_LIMIT = 50

# Stable keys consumed by the module and capability registries.
MEMBER_ACCOUNTS_MODULE = "member_accounts"
MACHINE_TIME_BOOKING_FEATURE = "machines.time_booking"
MACHINE_SESSIONS_FEATURE = "machines.sessions"
MACHINES_MAINTENANCE = "machines.maintenance"
MEMBER_ANSWERS_FEATURE = "membership.member_answers"
KIOSK_FEATURE = "inventory.kiosk"

# Managed hosting: the share of the platform's daily code mails kept for sign-up and account recovery. Codes anyone
# can ask for without an account may use the rest, so they can never silence account mail (aud-security F5).
ACCOUNT_CODE_MAIL_SHARE_PERCENT = 50

# How many e-mail addresses one member may try as a guest per hour, so the list of guests they brought is no way
# to test who has an account (aud-privacy F5).
SPONSOR_GUEST_INVITES_PER_HOUR = 10
# How many invitations one member may send per day in a space, counting those taken back: inviting and taking back
# must not become a way to try or to bother many addresses (decision 2290).
SPONSOR_GUEST_INVITES_PER_DAY = 20
