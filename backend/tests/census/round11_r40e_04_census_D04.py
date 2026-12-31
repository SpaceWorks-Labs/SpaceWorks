"""Lot E, shard 04: delivery, phone, export and hosting-request limits, no database."""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.ad_common_census_D04 import DAY, freeze, register
from tests.census.r40de_rows_census_D04 import ATOMIC, Rows, no_transactions
from tests.census.scenarios_census_D04 import EDGE


def _around(case):
    end = case.bounds[1]
    return end - EDGE, end, end + EDGE


def _drain(seen):
    def pick(_result):
        got = list(seen)
        seen.clear()
        return got
    return pick


def export_recovery(case, patch):
    """A waiting export is run while it has not expired; a running one is ended only after its deadline."""
    from apps.data_export import subject_tasks as tasks
    from apps.data_export.models import DataExportJob
    did = []
    patch.setattr(tasks, "transaction", ATOMIC)
    patch.setattr(tasks, "lock_makerspaces", lambda *a, **k: None)
    patch.setattr(tasks, "run_subject_export", lambda pk: did.append("run"))
    patch.setattr(tasks.services, "_fail_job", lambda *a, **k: did.append("fail"))
    patch.setattr(tasks, "record_failure", lambda *a: None)
    running = DataExportJob.Status.RUNNING
    end = case.bounds[1]
    freeze(patch, end)
    for expires, wanted in ((end - EDGE, (False, [])), (end, (False, [])), (end + EDGE, (True, ["run"]))):
        yield (NS(pk=1, status="pending", expires_at=expires),), {}, wanted, lambda got: (got, _drain(did)(got))
    for deadline, wanted in ((end - EDGE, ["fail"]), (end, []), (end + EDGE, []), (None, [])):
        job = NS(pk=1, status=running, makerspace_id=123, deadline_at=deadline)
        row = NS(pk=1, status="running", deadline_at=deadline)
        patch.setattr(tasks.rbac, "scope_for_scheduled_work", lambda rows, row=row, **k: Rows([row]))
        yield (job,), {}, wanted, _drain(did)


def expired_archives(case, patch):
    """An archive is due from its expiry instant; a freeze still renewed keeps its job."""
    from apps.data_export.models import DataExportJob
    end = case.bounds[1]

    def job(pk, expires, state="quiesced", lease=None, status="available"):
        gate = NS(state=state, lease_expires_at=lease or end - DAY)
        return NS(pk=pk, expires_at=expires, status=status, makerspace=NS(source_migration_gate=gate))

    patch.setattr(DataExportJob, "objects", Rows([
        job(1, end - EDGE), job(2, end), job(3, end + EDGE),
        job(4, end - DAY, lease=end - EDGE), job(5, end - DAY, lease=end), job(6, end - DAY, lease=end + EDGE),
        job(7, end - DAY, state="open"), job(8, end - DAY, status=DataExportJob.Status.RUNNING),
        job(9, end - DAY, state="migrated_out", lease=end + DAY)]))
    yield (end,), {}, [4, 5, 9, 1, 2], lambda found: [row.pk for row in found]


def stale_edit(case, patch):
    """The applicant's link is dead from its expiry instant, not one microsecond later."""
    no_transactions(patch)
    from apps.hosting_requests import workflow
    end = case.bounds[1]
    patch.setattr(workflow.tokens, "digest", lambda raw: raw)
    patch.setattr(workflow, "_transition", lambda row, state: None)
    patch.setattr(workflow.HostingRequestRevision, "objects", NS(create=lambda **k: None))
    patch.setattr(workflow.audit, "record", lambda *a, **k: None)
    patch.setattr(workflow.notifications, "schedule_new", lambda row: None)
    freeze(patch, end)
    for expires, dead in ((end - EDGE, True), (end, True), (end + EDGE, False), (None, False)):
        row = NS(status=workflow.S.CHANGES_REQUESTED, verification_expires_at=expires, save=lambda: None)
        patch.setattr(workflow, "_locked", lambda row=row, **k: row)
        yield ("token", {}), {}, workflow.HostingLinkExpired if dead else row, None


def identity_wait(case, patch):
    """A message held back to learn the recipient's identity is tried again after exactly five minutes."""
    no_transactions(patch)
    from apps.integrations import notification_delivery_claim as claim
    from apps.integrations.messaging import correlation, locks
    patch.setattr(claim, "transaction", ATOMIC)
    patch.setattr(locks, "lock_whatsapp_sender", lambda *a, **k: None)
    patch.setattr(claim, "lock_delivery_envelopes", lambda *a, **k: None)
    patch.setattr(claim, "retains_callback_identity", lambda row: True)
    patch.setattr(correlation, "claim_canonical_probe", lambda current: "wait")
    patch.setattr(correlation, "canonical_probe_reservation", lambda current: None)
    for at in _around(case):
        freeze(patch, at)
        current = NS(pk=1, makerspace_id=123, state="sending", attempt_count=1, claim_until=at, save=lambda: None)
        patch.setattr(claim.Delivery, "objects", Rows([current]))
        row = NS(pk=1, makerspace_id=123, sender_key="s", state="sending", attempt_count=1, claim_until=at)

        def pick(result, current=current):
            return result, current.state, current.next_attempt_at

        yield (row,), {}, (False, "retrying", at + timedelta(minutes=5)), pick


def provider_answer(case, patch):
    """A retry waits its own delay; an e-mail held back by the quota waits ten minutes."""
    no_transactions(patch)
    from apps.integrations import notification_delivery_result as module, operation_failure_hooks
    patch.setattr(module, "transaction", ATOMIC)
    patch.setattr(module.bounded, "check", lambda: None)
    patch.setattr(module, "lock_delivery_envelopes", lambda *a, **k: None)
    patch.setattr(module, "retains_callback_identity", lambda row: False)
    patch.setattr(module, "preparation_exhausted", lambda *a: False)
    patch.setattr(module, "remember", lambda row: None)
    patch.setattr(module, "safe_error", lambda result: "boom")
    patch.setattr(module, "randint", lambda a, b: 0)
    patch.setattr(operation_failure_hooks, "delivery", lambda row: None)

    def answer(at, **changes):
        freeze(patch, at)
        row = NS(pk=1, channel="email", makerspace_id=123, attempt_count=1, claim_until=at)
        current = NS(pk=1, makerspace_id=123, channel="email", state="sending", attempt_count=1, single_route=False, provider="x",
                     provider_id="", ambiguous_count=0, claim_until=at, accepted_at=None, sent_at=None,
                     failed_at=None, retryable=False, last_error="", save=lambda **k: None)
        patch.setattr(module.Delivery, "objects", Rows([current]))
        result = NS(ambiguous=False, dispatched=True, accepted=False, provider_id="", error_code="",
                    retryable=True, retry_after=0)
        result.__dict__.update(changes)
        return (row, result)

    for at in _around(case):
        for changes, delay in (({"error_code": "email_deferred"}, timedelta(minutes=10)),
                               ({}, timedelta(seconds=60)),
                               ({"retry_after": 900}, timedelta(seconds=900)),
                               ({"retry_after": 7200}, timedelta(seconds=3600))):
            yield answer(at, **changes), {}, at + delay, lambda current: current.next_attempt_at


def signed_challenge(case, patch):
    """A challenge answers a message only when it existed by the message's own second."""
    from apps.integrations import notification_wa_meta_callbacks as callbacks
    moment = case.bounds[1]
    patch.setattr(callbacks, "destination", lambda value: value)
    patch.setattr(callbacks, "destination_digest", lambda configuration, number: "identity")
    patch.setattr(callbacks, "message_text", lambda row: "A" * 43)
    patch.setattr(callbacks, "inbound_time", lambda value: moment)
    patch.setattr(callbacks, "digest", lambda text: "code")
    patch.setattr(callbacks.rbac, "scope_notification_policy", lambda rows, makerspace_id: rows.filter(
        makerspace_id=makerspace_id))
    configuration = NS(makerspace_id=123, generation=2, integration_identity="meta")

    def challenge(created, space=123):
        return NS(makerspace_id=space, configuration=configuration, integration_generation=2,
                  code_digest="code", consumed_at=None, created_at=created)

    second = timedelta(seconds=1)
    for created, space, wanted in ((moment + second - EDGE, 123, True), (moment + second, 123, False),
                                   (moment + second + EDGE, 123, False), (moment, 999, False)):
        patch.setattr(callbacks.NotificationEndpointChallenge, "objects", Rows([challenge(created, space)]))
        row = {"from": "1555", "id": "m1", "timestamp": "0"}
        yield (configuration, "messages", row), {}, wanted, lambda event: event.proof is not None


def access_token(case, patch):
    """The signed request lives 300 seconds; the answer is kept until a minute before it ends."""
    from apps.integrations import push_fcm
    claims, kept = [], []
    account = ('{"client_email": "a@x.test", "private_key": "k", "token_uri": "https://t.test",'
               ' "project_id": "p"}')
    row = NS(get_fcm_service_account=lambda: account)
    answer = {"access_token": "tok"}
    patch.setattr(push_fcm, "cache", NS(get=lambda key: None, set=lambda key, value, timeout: kept.append(timeout)))
    patch.setattr(push_fcm, "jwt", NS(encode=lambda payload, key, algorithm: claims.append(payload) or "a",
                                      PyJWTError=ValueError))
    patch.setattr(push_fcm, "requests", NS(post=lambda *a, **k: NS(status_code=200, json=lambda: dict(answer)),
                                           RequestException=OSError))

    def pick(_result):
        got = [(c["iat"], c["exp"]) for c in claims], list(kept)
        claims.clear()
        kept.clear()
        return got

    now = int(case.bounds[1].timestamp())
    patch.setattr(push_fcm, "time", NS(time=lambda: now))
    for expires_in, wanted in ((59, []), (60, []), (61, [1]), (3600, [3000]), (3059, [2999])):
        answer["expires_in"] = expires_in
        yield (row,), {}, ([(now, now + 300)], wanted), pick


def recovery_pass(case, patch):
    """One instant per pass: the rows are chosen and judged too late by the same clock."""
    from apps.integrations import mail_providers, notification_cutover, stale_pending as stale
    from apps.integrations.mail_providers import budget_config
    seen = []
    patch.setattr(budget_config, "free_profile", lambda: False)
    patch.setattr(notification_cutover, "sending_allowed", lambda: True)
    patch.setattr(stale, "_rows", lambda model, now: seen.append(now) or Rows([NS(pk=1)]))
    patch.setattr(stale, "is_stale", lambda log: True)
    patch.setattr(stale, "too_late", lambda log, now: bool(seen.append(now)))
    patch.setattr(stale, "send_again", lambda log: True)
    patch.setattr(stale, "_tell", lambda closed: None)
    for model in (stale.EmailLog, stale.NotificationDeliveryLog):
        patch.setattr(model, "objects", Rows([NS(pk=1)]))
    for at in _around(case):
        freeze(patch, at)
        yield (), {}, ({"sent": 2, "closed": 0, "refused": 0}, [at] * 4), lambda got: (got, _drain(seen)(got))


def live_session(case, patch):
    """A refresh token counts until, not at, its expiry instant, and only for this account."""
    from apps.integrations import views_push
    end = case.bounds[1]
    freeze(patch, end)
    device = NS(device_grant=NS(pk=4, attestation_subject_fingerprint="f"), user_id=5)

    def token(expires, user=5):
        grant = NS(user_id=user, status=views_push.DeviceGrant.Status.ACTIVE, attestation_subject_fingerprint="f")
        return NS(family=NS(grant_id=4, grant=grant, revoked_at=None), blacklisted_at=None, expires_at=expires)

    for expires, user, wanted in ((end - EDGE, 5, False), (end, 5, False), (end + EDGE, 5, True),
                                  (end + DAY, 6, False)):
        patch.setattr(views_push.DeviceRefreshToken, "objects", Rows([token(expires, user)]))
        yield (device,), {}, wanted, None


def retired_phone(case, patch):
    """A freed phone keeps the first instant it was marked, else this one."""
    from apps.integrations import views_push
    from apps.integrations.models_tracking import PushDeliveryAttempt
    from apps.notifications.models_push import MemberPushDelivery
    patch.setattr(PushDeliveryAttempt, "objects", Rows([]))
    patch.setattr(MemberPushDelivery, "objects", Rows([]))
    earlier = case.bounds[0]
    for at in _around(case):
        freeze(patch, at)
        for had, wanted in ((None, at), (earlier, earlier)):
            device = NS(pk=1, invalidated_at=had, save=lambda **k: None)
            yield (device,), {}, wanted, lambda _result, device=device: device.invalidated_at


def unknown_push(case, patch):
    """A send whose lease has ended by now is an unknown outcome; its parent is held with it."""
    no_transactions(patch)
    from apps.notifications import tasks
    end = case.bounds[1]
    freeze(patch, end)
    patch.setattr(tasks, "lock_delivery_envelopes", lambda *a, **k: None)
    seen = []

    def hold(children, now):
        seen.append(now)
        for row in children.filter(status="sending", lease_until__lte=now):
            row.status = "held"

    patch.setattr(tasks, "hold_expired", hold)

    for lease, wanted in ((end - EDGE, "held"), (end, "held"), (end + EDGE, "queued"), (None, "queued")):
        seen.clear()
        child = NS(status="sending", lease_until=lease, envelope_delivery_id=1)
        parent = NS(pk=1, state="queued", retryable=True, next_attempt_at=end, last_error="", updated_at=None)
        other = NS(pk=2, state="queued", retryable=True, next_attempt_at=end, last_error="", updated_at=None)
        rows = Rows([parent, other])
        patch.setattr(tasks.NotificationDelivery, "objects", rows)
        patch.setattr(tasks.rbac, "scope_notification_policy", lambda qs, makerspace_id, rows=rows: rows)
        # A lease of None can only be held by the database-side hold; the parent still is not touched here.
        expected = (wanted if lease is not None else "queued", "queued")
        yield (Rows([child]), 123), {}, expected, lambda _result, a=parent, b=other: (a.state, b.state)


CASES = register((
    ("data_export.subject_tasks", "_recover", export_recovery),
    ("data_export.tasks", "frozen_expired_jobs", expired_archives),
    ("hosting_requests.workflow", "resubmit", stale_edit),
    ("integrations.notification_delivery_claim", "prepare_claimed_whatsapp", identity_wait),
    ("integrations.notification_delivery_result", "record_result", provider_answer),
    ("integrations.notification_wa_meta_callbacks", "verified_item_event", signed_challenge),
    ("integrations.push_fcm", "fcm_access_token", access_token),
    ("integrations.stale_pending", "recover", recovery_pass),
    ("integrations.views_push", "_has_live_session", live_session),
    ("integrations.views_push", "_retire", retired_phone),
    ("notifications.tasks", "_hold_unknown_push", unknown_push),
))
