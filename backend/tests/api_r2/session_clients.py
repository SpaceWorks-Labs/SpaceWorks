"""One staff member in each kind of session: the browser, their own phone, and a token."""
from apps.accounts import mfa_policy
from tests.accounts.mfa_helpers import enrolled
from tests.data_export.test_export_tokens_2458 import own_phone, staff_token
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client


def phone_client(person, space):
    """The app signs staff in with two-step sign-in only."""
    row, _secret = enrolled(person)
    mfa_policy.stamp(person, row)
    return own_phone(person, space)


def staff_client(kind, person, space, monkeypatch):
    if kind == "browser":
        return member_client(person, False)
    return phone_client(person, space) if kind == "phone" else staff_token(kind, person, space, monkeypatch)
