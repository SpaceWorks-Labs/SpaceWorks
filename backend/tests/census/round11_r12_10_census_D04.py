"""Round 12 shard 10 (decisions 832, 898): the borrower e-mail code - resend cooldown and code lifetime on ELAPSED time.

``contact_verification.issue_code`` refuses a second code while ``last_sent_at >= now - EMAIL_VERIFICATION_RESEND_COOLDOWN`` (inclusive: still refused AT the cooldown end, allowed one microsecond
later) and a new code lives ``EMAIL_VERIFICATION_TTL`` from the send instant. The anonymous principal's challenge is stored at the scenario day's END; outbound mail and the platform OTP quota
are replaced by fakes (neither is under test).
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r5_world_census_D04 import freeze, tenants
from tests.census.scenarios_census_D04 import EDGE, key

HOUR = timedelta(hours=1)


def issue_code(invoke, case, patch):
    from rest_framework.exceptions import Throttled
    from apps.accounts.constants import EMAIL_VERIFICATION_RESEND_COOLDOWN, EMAIL_VERIFICATION_TTL
    from apps.accounts.models import EmailVerificationChallenge
    from apps.hardware_requests import contact_verification as module
    end = case.bounds[1]
    patch.setattr("apps.integrations.email.send_email_verification_otp", lambda *args, **kwargs: True)
    patch.setattr("apps.makerspaces.limits.reserve_platform_otp_quota", lambda **kwargs: True)
    for shift, refused in ((-EDGE, True), (timedelta(0), True), (EDGE, False)):
        own = tenants(mk_world(case))[0]
        email = f"r12-{uuid4().hex[:10]}@example.test"
        principal = module.get_or_create_anonymous_requester(own.space)
        stored = module.email_key(own.space, module.normalize_email(email))
        fill(EmailVerificationChallenge, own.ctx, user=principal, email=stored, code_digest="x" * 8,
             expires_at=end + HOUR, last_sent_at=end - EMAIL_VERIFICATION_RESEND_COOLDOWN)
        freeze(patch, end + shift)
        try:
            invoke(own.space, email)
        except Throttled:
            assert refused, (case.name, shift)
        else:
            assert not refused, (case.name, shift)
            row = EmailVerificationChallenge.objects.filter(user=principal, email=stored).order_by("-pk").first()
            assert row.last_sent_at == end + shift and row.expires_at == end + shift + EMAIL_VERIFICATION_TTL, (case.name, shift)


_C = "hardware_requests.contact_verification"
CASES = {key(_C, "issue_code"): callable_case(key(_C, "issue_code"), issue_code)}
DATABASE_CASES = set(CASES)
