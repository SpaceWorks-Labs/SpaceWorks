"""Round 22A shard 02 (decisions 627, 760, 898): integration health, digests, fan-out ordering, outbox sweep, delivery retention, invite eligibility, IP block listing.

Every window is an ELAPSED duration or a stored instant (15 min stalled mail, 10 min worker heartbeat, 30 min ordering wait, 90 / 365 day retention, an invitation's ``expires_at``), never a
tenant calendar day, so each proof is the exact microsecond rule in a New York space whose local midnight differs from UTC (``round11_r19_world.stored``).

* ``health_status._email_section``      a pending mail is STALLED when ``created_at < now - 15 min`` (strict)
* ``health_status._worker_section``     the heartbeat is stale when ``last_seen < now - 10 min`` (strict), only with a broker configured
* ``notification_digest.collect_digest``  a digest envelope is collected when ``available_at <= now`` (inclusive) and marked processed
* ``fanout_jobs._blocked_by_earlier``   a later job waits for an earlier open one while ``now - created_at <= 30 min`` (inclusive), then proceeds
* ``notification_tasks.sweep_notification_outbox``  an envelope is queued when ``available_at <= now`` (inclusive)
* ``notification_retention.expired_deliveries``  a terminal SMS leg expires when ``created_at < now - 90 d`` (delivered) / ``- 365 d`` (failed), strict
* ``invite_chat.invite_eligible``       an invitation is eligible while ``expires_at > now`` (strict)
* ``login_security.Command._list``      an automatic IP block is listed while ``blocked_until > now`` (strict)
"""
import io
from datetime import timedelta
from types import SimpleNamespace as NS
from unittest import mock
from uuid import uuid4

from django.core.cache import cache

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r19_world_census_D04 import make, refetched, stored
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.scenarios_census_D04 import key
from tests.census.round11_mk_world_census_D04 import fill

ZERO = timedelta()
_ENV = "apps.integrations.models_contract.NotificationEnvelope"
_DELIVERY = "apps.integrations.models_contract.NotificationDelivery"


def _envelope(field, **extra):
    base = dict(feature="census", event="digest", audience="member", source_kind="census", dedup_key=lambda t, v: "r22a-" + uuid4().hex,
                recipient=lambda t, v: t.member)
    return refetched(make(_ENV, field, **{**base, **extra}))


def _digest_row(tenant, value):
    return _envelope("available_at", timing_policy="digest")(tenant, value)


def _collect(invoke, tenant, at, row):
    invoke(row)
    row.refresh_from_db()
    return [row.pk] if row.processed_at is not None else []


def _blocked(tenant, value):
    from django.contrib.contenttypes.models import ContentType
    from apps.integrations.fanout_jobs import LEGACY_KIND
    subject = dict(subject_type=ContentType.objects.get_for_model(type(tenant.space)), subject_id=str(tenant.space.pk))
    earlier = _envelope("created_at", source_kind=LEGACY_KIND, context={"fanout": "j"}, **subject)(tenant, value - timedelta(hours=5))
    later = _envelope("created_at", source_kind="census-later", **subject)(tenant, value)
    assert earlier.pk < later.pk
    return later


def _deliveries(invoke, tenant, at, row):
    recorded = []
    from apps.integrations import notification_tasks
    with mock.patch.object(notification_tasks.deliver_envelope, "delay", lambda pk: recorded.append(pk)):
        invoke()
    return [row.pk] if row.pk in recorded else []


def _delivery(state, extra):
    def build(tenant, value):
        from apps.integrations.models_contract import NotificationEnvelope
        from tests.census.round11_mk_world_census_D04 import stamp
        envelope = fill(NotificationEnvelope, tenant.ctx, makerspace=tenant.space, recipient=tenant.member, feature="census", event="e", audience="member",
                        source_kind="census", dedup_key="r22a-" + uuid4().hex, processed_at=value)
        stamp(envelope, processed_at=value)
        return refetched(make(_DELIVERY, "created_at", envelope=envelope, channel="sms", state=state, retryable=False, target_key=lambda t, v: "r22a-" + uuid4().hex[:20],
                              provider="twilio", **extra))(tenant, value)
    return build


def _invitation(tenant, value):
    from apps.accounts.models_staff_invitations import StaffInvitation
    from apps.makerspaces.models import MakerspaceRole
    role = MakerspaceRole.objects.filter(makerspace=tenant.space).first()
    row = fill(StaffInvitation, tenant.ctx, makerspace=tenant.space, role=role, created_by=tenant.actor, token_digest=uuid4().hex + uuid4().hex[:32], expires_at=value)
    row.refresh_from_db()
    return row


def _eligible(invoke, tenant, at, row):
    envelope = NS(context={"invite_feature": "staff_roles"}, audience="member", source_id=row.pk, makerspace_id=tenant.space.pk)
    return invoke(envelope)


def _block(tenant, value):
    from apps.accounts.models_ip_access import IPAutoBlock
    row = IPAutoBlock.objects.create(ip_key=uuid4().hex + uuid4().hex[:32], network="203.0.113." + str(uuid4().int % 250) + "/32", blocked_until=value)
    return row


def worker_section(invoke, case, patch):
    from django.conf import settings as django_settings
    from apps.integrations import health_status
    end = case.bounds[1]
    patch.setattr(django_settings, "CELERY_TASK_ALWAYS_EAGER", False)
    patch.setattr(django_settings, "CELERY_BROKER_URL", "redis://census.example.test:6379/0")
    for at, stale in zip((end - EDGE, end, end + EDGE), (False, False, True), strict=True):
        cache.set(health_status.WORKER_HEARTBEAT_CACHE_KEY, (end - timedelta(minutes=health_status.WORKER_STALE_MINUTES)).isoformat(), timeout=None)
        freeze(patch, at)
        assert invoke()["stale"] is stale, (case.name, at)  # strict: exactly 10 minutes old is still fresh
    cache.delete(health_status.WORKER_HEARTBEAT_CACHE_KEY)
    assert invoke()["stale"] is True, case.name  # a broker without any heartbeat is stale
    patch.setattr(django_settings, "CELERY_TASK_ALWAYS_EAGER", True)
    assert invoke()["stale"] is False, case.name


def list_blocks(invoke, case, patch):
    from importlib import import_module
    from apps.accounts.models_ip_access import IPAutoBlock
    command = import_module("apps.accounts.management.commands.login_security").Command()
    end = case.bounds[1]
    for at, present in zip((end - EDGE, end, end + EDGE), (True, False, False), strict=True):
        IPAutoBlock.objects.all().delete()
        row = _block(None, end)
        out = io.StringIO()
        freeze(patch, at)
        command.stdout = mock.Mock(write=lambda text, *a, **k: out.write(text))
        invoke(command)
        assert (row.network in out.getvalue()) is present, (case.name, at)


def _k(module, name):
    return key(module, name)


def _case(module, name, checks, call, **options):
    return _k(module, name), stored(_k(module, name), checks, call, **options)


_STALLED = make("apps.integrations.models_email.EmailLog", "created_at", status="pending", to_email="r22a@example.test", subject="s")
CASES = dict((
    _case("integrations.health_status", "_email_section", ((_STALLED, "due_lt", timedelta(minutes=15)),),
          lambda invoke, tenant, at, row: [row.pk] if invoke(tenant.space)["stalled"] else []),
    _case("integrations.notification_digest", "collect_digest", ((_digest_row, "due_lte", ZERO),), _collect, scoped=False, per_probe=True),
    _case("integrations.fanout_jobs", "_blocked_by_earlier", ((_blocked, "live_gte", timedelta(minutes=30)),),
          lambda invoke, tenant, at, row: [row.pk] if invoke(row) else [], scoped=False),
    _case("integrations.notification_tasks", "sweep_notification_outbox", ((_envelope("available_at"), "due_lte", ZERO),), _deliveries, scoped=False, per_probe=True),
    _case("integrations.notification_retention", "expired_deliveries",
          ((_delivery("delivered", {}), "due_lt", timedelta(days=90)), (_delivery("failed", {}), "due_lt", timedelta(days=365))),
          lambda invoke, tenant, at, row: invoke(type(row).objects.filter(pk=row.pk), at, mappings_verified=True), scoped=False),
    _case("integrations.invite_chat", "invite_eligible", ((_invitation, "live_gt", ZERO),), _eligible, scoped=False, flag=True),
    (_k("integrations.health_status", "_worker_section"), callable_case(_k("integrations.health_status", "_worker_section"), worker_section)),
    (_k("accounts.management.commands.login_security", "Command._list"), callable_case(_k("accounts.management.commands.login_security", "Command._list"), list_blocks)),
))
DATABASE_CASES = set(CASES)
