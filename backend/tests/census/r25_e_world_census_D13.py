"""Round 25 (lane e, `r25e`): the event-reimbursement world as plain helpers (no pytest fixture).

`tests/event_reimbursements/conftest.py::make_world` is a pytest fixture over the `settings` fixture. A census case builds its
own tenant with `switches_census_D13.world` and cannot take a fixture, so the body is ported here: the settings the fixture
sets become `overridden(space)` (an `override_settings` context a seed and every phase of a case enter), and the programme /
pool / people it builds are made on the census tenant. The conftest is imported only for its plain helpers (`cmd`,
`keyless_setup`), never edited. Django and the app modules are imported lazily.
"""
import base64
from types import SimpleNamespace

_MASTER = []


def _master_key():
    from cryptography.fernet import Fernet
    if not _MASTER:
        _MASTER.append(Fernet.generate_key().decode())
    return _MASTER[0]


def overridden(space):
    """The fixture's settings for this tenant (PII off, local broker, payout templates, credential keys)."""
    from django.conf import settings
    from django.test import override_settings
    from apps.encryption.cache import dek_cache
    dek_cache.clear()
    policies = {**getattr(settings, 'EVENT_PAYOUT_TENANT_POLICIES', {}),
                str(space.pk): {'templates': [('IN', 'cash', 'cash', 1), ('IN', 'bank_transfer', 'in_bank', 1)]}}
    return override_settings(
        PII_ENCRYPTION_ENABLED=False, PII_KEY_BROKER='local', PII_MASTER_KEY=_master_key(), PII_SEARCH_HASH_KEY='',
        EVENT_PAYOUT_ENABLED_TEMPLATES=(('IN', 'cash'), ('IN', 'bank_transfer')), EVENT_PAYOUT_TENANT_POLICIES=policies,
        EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION=1,
        EVENT_REGISTRATION_CREDENTIAL_KEYS={'1': base64.b64encode(b'r' * 32).decode()},
        EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY=base64.b64encode(b'd' * 32).decode())


def build_world(space, total=1000000):
    """The fixture's `build()` on the census tenant: finance manager, member owner, published event, enabled programme."""
    from datetime import timedelta
    from django.db import transaction
    from django.utils import timezone
    from apps.accounts import reauthentication
    from apps.accounts.models import User
    from apps.event_reimbursements import programme_workflow
    from apps.event_reimbursements.budget_models import ReimbursementBudgetPool
    from apps.event_reimbursements.config_models import ReimbursementProgramme
    from apps.events.models import Event
    from tests.accounts.account_factories import make_staff
    from tests.accounts.test_reauthentication import PASSWORD, request as session_request
    from tests.event_reimbursements.conftest import cmd, keyless_setup
    suffix = str(space.pk)
    with overridden(space), transaction.atomic():
        manager = make_staff(space, username='r25e-finance-' + suffix, password=PASSWORD)
    with overridden(space):
        owner = User.objects.create_user(username='r25e-maker-' + suffix, account_kind='member', password=PASSWORD,
                                         email='r25e-maker-' + suffix + '@example.test', phone='+919876543210',
                                         email_verified_at=timezone.now())
        start = timezone.now() + timedelta(days=3)
        event = Event.objects.create(makerspace=space, title='Ordinary workshop', starts_at=start,
                                     ends_at=start + timedelta(days=1), status='published', is_public=True,
                                     location='Workshop', location_kind='indoor', registration_audience='accounts')
        finance = session_request(manager)
        reauthentication.verify(finance, password=PASSWORD)
        with keyless_setup():
            creation = programme_workflow.create_or_get(request=finance, event_id=event.pk, data=cmd(
                currency='INR', initial_total_minor=total, initial_settings={}))
            programme = ReimbursementProgramme.objects.get(pk=creation['id'])
            pool = ReimbursementBudgetPool.objects.get(pk=creation['pool_id'])
            programme_workflow.configure(request=finance, event_id=event.pk, data=cmd(
                programme.version, policy_revision=programme.finance_policy_revision, settings={'enabled': True},
                pool_id=pool.pk, expected_pool_version=pool.version, budget_delta_minor=0, reason_code='approved'))
        programme.refresh_from_db()
        pool.refresh_from_db()
        world = SimpleNamespace(space=space, manager=manager, owner=owner, event=event, programme=programme, pool=pool,
                                finance=finance, member_session=session_request(owner, surface='member'),
                                hackathon=False)
    space._d13_r25e_world = world
    return world


def world_of(space):
    """The built world with a fresh finance session (the reauthentication window is ten minutes)."""
    from apps.accounts import reauthentication
    from tests.accounts.test_reauthentication import PASSWORD
    world = space._d13_r25e_world
    reauthentication.verify(world.finance, password=PASSWORD)
    world.event.refresh_from_db()
    world.programme.refresh_from_db()
    world.pool.refresh_from_db()
    return world


def seed_world(space):
    build_world(space)


def seed_staff_registration(space):
    """The finance manager is registered, so a staff claim has a payee registration (`file_claim` needs one)."""
    from apps.events.services_registration import register
    from django.utils import timezone
    from apps.accounts.models import User
    world = build_world(space)
    User.objects.filter(pk=world.manager.pk).update(email='r25e-fin-%d@example.test' % space.pk, phone='+919876543211',
                                                     email_verified_at=timezone.now())
    world.manager.refresh_from_db()
    with overridden(space):
        register(world.event, member=world.manager, actor=world.manager)


def seed_offered_award(space):
    """An offered award with its reminder schedule row (the `test_reminders` journey)."""
    from datetime import timedelta
    from django.utils import timezone
    from apps.event_reimbursements import award_workflow
    from apps.event_reimbursements.models import GrantAward
    from apps.event_reimbursements.reminders import discover_awards
    from apps.operations.models_reminders import ReminderSchedule
    from tests.event_reimbursements.conftest import cmd
    from tests.event_reimbursements.helpers import requested
    world = build_world(space)
    with overridden(space):
        grant = requested(world)
        world.pool.refresh_from_db()
        award_workflow.decide(request=world.finance, event_id=world.event.pk, request_id=grant.pk, data=cmd(
            grant.version, outcome='award', amount_minor=10000, currency='INR', reason_code='need_based',
            expected_award_version=None, expected_pool_version=world.pool.version))
        award = GrantAward.objects.get(request=grant)
        subject = list(discover_awards(space, timezone.now(), 1, timezone.get_current_timezone()))[0]
        space._d13_r25e_award = award
        space._d13_r25e_schedule = ReminderSchedule.objects.create(
            makerspace=space, source='event_reimbursements.award_accept', subject=subject.subject, kind=subject.kind,
            offset_seconds=subject.offsets[-1], due_at=subject.due_at,
            remind_at=subject.due_at + timedelta(seconds=subject.offsets[-1]))
