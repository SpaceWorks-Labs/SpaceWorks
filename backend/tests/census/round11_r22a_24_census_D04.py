"""Round 22A shard 24 (decisions 627, 760, 898): free-profile mail and channel drains.

Both drains select by stored instants (``email_retry_at <= now`` inclusive; a failed channel delivery retries when ``updated_at <= now - 60 s`` inclusive), never a tenant day. The heavy delivery callee is
replaced by a recorder so the SELECTION - the function's own time rule - is observed exactly at ``end - 1us / end / end + 1us`` (the proof is the set of rows the drain hands to delivery).

* ``mail_providers.outbox.drain``                   a retryable mail is due from ``email_retry_at <= now`` (inclusive)
* ``mail_providers.channel_chunks.drain_channels``  a failed channel delivery is due again from ``updated_at <= now - 60 s`` (inclusive)
"""
import time
from datetime import timedelta
from types import SimpleNamespace as NS
from unittest import mock

from django.conf import settings

from tests.census.round11_r19_world_census_D04 import make, stored
from tests.census.scenarios_census_D04 import key

ZERO = timedelta()


def _free(patch):
    patch.setattr(settings, "SPACEWORKS_DEPLOYMENT_PROFILE", "free")


def _drain(invoke, tenant, at, row):
    from apps.integrations.mail_providers import outbox
    seen = []
    with mock.patch.object(outbox, "_deliver_candidate", lambda candidate, guard: seen.append(candidate.pk) or 1):
        invoke(monotonic_deadline=time.monotonic() + 60, limit=20)
    return [row.pk] if row.pk in seen else []


def _channels(invoke, tenant, at, row):
    seen = []
    with mock.patch("apps.integrations.tasks._claim_notification_log", lambda pk: NS(pk=pk)), \
            mock.patch("apps.integrations.dispatch_channels._deliver_notification", lambda log: seen.append(log.pk)):
        invoke(NS(check=lambda: None), 0)
    return [row.pk] if row.pk in seen else []


_MAIL = make("apps.integrations.models_email.EmailLog", "email_retry_at", status="failed", email_retryable=True, to_email="r22a@example.test", subject="s")
_LOG = make("apps.integrations.models_notifications.NotificationDeliveryLog", "updated_at", status="failed", error="notification_delivery_failed:census", attempts=1, text_body="x")
CASES = dict((
    (key("integrations.mail_providers.outbox", "drain"), stored(key("integrations.mail_providers.outbox", "drain"), ((_MAIL, "due_lte", ZERO),), _drain, prepare=_free)),
    (key("integrations.mail_providers.channel_chunks", "drain_channels"),
     stored(key("integrations.mail_providers.channel_chunks", "drain_channels"), ((_LOG, "due_lte", timedelta(seconds=60)),), _channels)),
))
DATABASE_CASES = set(CASES)
