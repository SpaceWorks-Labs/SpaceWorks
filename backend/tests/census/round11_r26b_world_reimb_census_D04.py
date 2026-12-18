"""Round 26B reimbursement journey world (decisions 627, 760, 996): ``tests/event_reimbursements/conftest.py::make_world`` as a PLAIN function.

The pytest fixture needs ``settings`` and a test clock; here the settings go through ``patch.setattr`` on ``django.conf.settings`` (undone with the scenario's
monkeypatch) and the clock is frozen with ``freeze``. The same factories build the same journey: a finance manager with a fresh password re-authentication, a member,
an event 3 days ahead of the frozen clock, and an enabled programme with one budget pool. Every adapter using it is a TRANSACTIONAL case (the mandatory-encrypted
finance rows refuse an atomic block), so each probe builds its own world under unique slugs and nothing is rolled back.

``refused(call)`` returns the typed ``PayoutError`` code (``require(...)``) or ``None``; ``fresh(world)`` re-authenticates the finance session at the CURRENT frozen clock.
"""
import base64
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from django.conf import settings as django_settings

from tests.census.round11_r5_world_census_D04 import freeze

DAY = timedelta(days=1)


def refused(call):
    from apps.payments.event_payouts.errors import PayoutError
    try:
        call()
    except PayoutError as error:
        return error.detail["code"]
    return None


def fresh(world):
    """Finance and member sessions at the current (frozen) instant."""
    from apps.accounts import reauthentication
    from tests.accounts.test_reauthentication import PASSWORD, request as session_request
    world.finance = session_request(world.manager)
    reauthentication.verify(world.finance, password=PASSWORD)
    world.member_session = session_request(world.owner, surface="member")
    return world


def reimb_world(patch, at, *, total=1000000, event_days=1):
    """The make_world journey with the clock frozen at ``at``; the event runs ``[at + 3d, at + 3d + event_days d)``."""
    from cryptography.fernet import Fernet
    from django.db import transaction
    from apps.accounts import reauthentication
    from apps.accounts.models import User
    from apps.encryption.cache import dek_cache
    from apps.event_reimbursements import programme_workflow
    from apps.event_reimbursements.budget_models import ReimbursementBudgetPool
    from apps.event_reimbursements.config_models import ReimbursementProgramme
    from apps.events.models import Event
    from apps.makerspaces.models import Makerspace
    from tests.accounts.account_factories import make_staff
    from tests.accounts.test_reauthentication import PASSWORD, request as session_request
    from tests.event_reimbursements.conftest import cmd, keyless_setup
    freeze(patch, at)
    for name, value in (("PII_ENCRYPTION_ENABLED", False), ("PII_KEY_BROKER", "local"), ("PII_MASTER_KEY", Fernet.generate_key().decode()),
                        ("PII_SEARCH_HASH_KEY", ""), ("EVENT_PAYOUT_ENABLED_TEMPLATES", (("IN", "cash"), ("IN", "bank_transfer"))),
                        ("EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION", 1),
                        ("EVENT_REGISTRATION_CREDENTIAL_KEYS", {"1": base64.b64encode(b"r" * 32).decode()}),
                        ("EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY", base64.b64encode(b"d" * 32).decode())):
        patch.setattr(django_settings, name, value, raising=False)
    dek_cache.clear()
    suffix = uuid4().hex[:10]
    space = Makerspace.objects.create(name="Travel support", slug="travel-" + suffix, timezone="America/New_York")
    patch.setattr(django_settings, "EVENT_PAYOUT_TENANT_POLICIES", {**getattr(django_settings, "EVENT_PAYOUT_TENANT_POLICIES", {}),
        str(space.pk): {"templates": [("IN", "cash", "cash", 1), ("IN", "bank_transfer", "in_bank", 1)]}}, raising=False)
    space.enabled_modules = ["events", "event_reimbursements", "request_workflow"]
    space.enabled_features = list(set(space.enabled_features) | {"events.account_registration", "events.hackathons"})
    space.save(update_fields=["enabled_modules", "enabled_features"])
    with transaction.atomic():
        manager = make_staff(space, username="finance-" + suffix, password=PASSWORD)
    owner = User.objects.create_user(username="maker-" + suffix, account_kind="member", password=PASSWORD,
        email="maker-" + suffix + "@example.test", phone="+919876543210", email_verified_at=at)
    start = at + 3 * DAY
    event = Event.objects.create(makerspace=space, title="Ordinary workshop", starts_at=start, ends_at=start + event_days * DAY,
        status="published", is_public=True, location="Workshop", location_kind="indoor", registration_audience="accounts")
    finance = session_request(manager)
    reauthentication.verify(finance, password=PASSWORD)
    with keyless_setup():
        creation = programme_workflow.create_or_get(request=finance, event_id=event.pk,
            data=cmd(currency="INR", initial_total_minor=total, initial_settings={}))
        programme = ReimbursementProgramme.objects.get(pk=creation["id"])
        pool = ReimbursementBudgetPool.objects.get(pk=creation["pool_id"])
        programme_workflow.configure(request=finance, event_id=event.pk, data=cmd(programme.version,
            policy_revision=programme.finance_policy_revision, settings={"enabled": True}, pool_id=pool.pk,
            expected_pool_version=pool.version, budget_delta_minor=0, reason_code="approved"))
    programme.refresh_from_db()
    pool.refresh_from_db()
    return NS(space=space, manager=manager, owner=owner, event=event, programme=programme, pool=pool, finance=finance,
              member_session=session_request(owner, surface="member"), hackathon=False)


CASES = {}  # the loader skips an empty group; this module registers nothing itself
DATABASE_CASES = set()
