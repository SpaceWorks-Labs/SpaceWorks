"""GAP-MEMBER2C (decisions 1169, 1174): the per-person PII reveal page when the reveal cannot be granted.

The live reveal is `test_control_reveal_page_needs_a_reason_and_records_it`. Here the closed paths, each leaves no grant:

* a second reveal while the first 30-minute window is still open is refused on the form and opens no second grant;
* a platform account is not masked, so revealing it is refused on the form and opens no grant;
* a person who does not exist is a 403 page and opens no grant.
"""
import pytest

from apps.accounts.models import User
from apps.accounts.models_pii_access import PlatformPiiAccessGrant
from tests.accounts.test_pii_presentation import REASON, control, ctx  # noqa: F401  (fixture)

pytestmark = pytest.mark.django_db


def _grants():
    return PlatformPiiAccessGrant.objects.count()


def test_a_second_reveal_while_the_window_is_open_opens_no_second_grant(ctx):  # noqa: F811
    browser, url = control(ctx.root), f"/control/accounts/user/{ctx.member.pk}/pii-reveal/"
    assert browser.post(url, {"reason": REASON}).status_code == 302
    again = browser.post(url, {"reason": REASON})
    assert again.status_code == 200 and again.context["form"].non_field_errors()
    assert _grants() == 1


def test_revealing_a_platform_account_or_a_missing_person_opens_no_grant(ctx):  # noqa: F811
    browser = control(ctx.root)
    other_root = User.objects.create_superuser("mask-root-2", email="root2@mask.test", password="x" * 20)
    refused = browser.post(f"/control/accounts/user/{other_root.pk}/pii-reveal/", {"reason": REASON})
    assert refused.status_code == 200 and refused.context["form"].non_field_errors()
    missing = browser.post("/control/accounts/user/999999/pii-reveal/", {"reason": REASON})
    assert missing.status_code == 403
    assert _grants() == 0
