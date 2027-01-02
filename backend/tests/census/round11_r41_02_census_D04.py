"""Scanner round r41, part 2: push and reminder leases, held notices and the platform's "right now" counts."""
from types import SimpleNamespace as NS

from tests.census.round11_r40a_00_census_D04 import Rows, STEPS, ZERO, case_of, matches, row, table
from tests.census.scenarios_census_D04 import EDGE
from tests.census.adapters.d04_callables import callable_case

AHEAD = (False, False, True)


def reclaim(invoke, case, patch):
    ended = [matches(row(1, status="sending", lease_until=case.now + step), invoke(case.now)) for step in STEPS]
    assert ended == [True, False, False], case.name  # a lease is held up to and including its last instant
    assert matches(row(2, status="pending", lease_until=None), invoke(case.now))
    assert not matches(row(3, status="sent", lease_until=case.now - EDGE), invoke(case.now))


class _Posture(Rows):
    """``values().annotate`` over audit actions and ``aggregate`` of filtered counts."""

    def values(self, *names):
        self.grouped = names
        return self

    def annotate(self, **counts):
        found = {}
        for item in self.rows:
            label = tuple(getattr(item, name) for name in self.grouped)
            found[label] = found.get(label, 0) + 1
        return [dict(zip(self.grouped, label), n=n) for label, n in found.items()]

    def aggregate(self, **counts):
        return {name: sum(matches(item, count.filter.source_expressions[0]) for item in self.rows)
                for name, count in counts.items()}


def posture(invoke, case, patch):
    from apps.accounts.models_social import SocialIdentity
    from apps.accounts.models_webauthn import WebAuthnCredential
    from apps.apiclients.models import ApiClient
    from apps.audit.models import AuditLog
    table(patch, SocialIdentity, kind=_Posture)
    table(patch, WebAuthnCredential)
    start, name = case.now - (case.bounds[1] - case.bounds[0]), "account.purged"
    for step, rotating in zip(STEPS, AHEAD):
        table(patch, ApiClient, row(1, is_active=True, previous_secret_valid_until=case.now + step,
                                    last_seen_at=case.now), kind=_Posture)
        table(patch, AuditLog, row(1, action=name, created_at=case.now + step),
              row(2, action=name, created_at=start + step), kind=_Posture)
        got = invoke(Rows(), start, case.now)
        assert got["api_clients"]["rotating"] == int(rotating), (case.name, step)
        counted = {item["action"]: item["count"] for item in got["sensitive_actions"]}[name]
        assert counted == int(step < ZERO) + int(step >= ZERO), (case.name, step, counted)
        table(patch, ApiClient, row(1, is_active=True, previous_secret_valid_until=None, last_seen_at=start + step),
              kind=_Posture)
        assert invoke(Rows(), start, case.now)["api_clients"]["unused_in_window"] == int(step < ZERO), (case.name, step)


def platform_blocks(invoke, case, patch):
    from apps.accounts.models_ip_access import IPAutoBlock
    from apps.accounts.models_login_risk import SecurityAlert
    from apps.backup.models import BackupArchive
    from apps.integrations.models_email import EmailLog
    from apps.operations import platform_overview_ops as module
    patch.setattr(module, "in_window", lambda rows, *args: rows)
    for model in (SecurityAlert, BackupArchive, EmailLog):
        table(patch, model)
    for step, active in zip(STEPS, AHEAD):
        table(patch, IPAutoBlock, row(1, blocked_until=case.now + step))
        assert invoke(None, case.now)["ip_blocks_active"] == int(active), (case.name, step)


def locked_step(invoke, case, patch):
    from apps.operations import reminder_handover as module
    for step, due in zip(STEPS, (True, True, False)):
        item = row(1, state=module.ReminderSchedule.State.PENDING, remind_at=case.now + step)
        patch.setattr(module, "_reminders", lambda space, item=item: Rows(item))
        assert (invoke(None, 1, case.now) is item) is due, (case.name, step)


def held(invoke, case, patch):
    from apps.integrations.models import EmailLog
    from apps.integrations.models_contract import NotificationDelivery
    from apps.space_controls import held_notices as module
    patch.setattr(module, "apps", NS(is_installed=lambda name: False))
    table(patch, EmailLog)

    def delivery(pk, until, channel):
        return row(pk, makerspace_id=1, historical=False, state="retrying", retryable=True, claim_until=until,
                   channel=channel, ambiguous_count=0, last_error="", envelope_id=pk)

    claims = [delivery(i, case.now + step, "email") for i, step in enumerate(STEPS)]
    table(patch, NotificationDelivery, *claims, delivery(3, None, "email"), delivery(4, case.now - EDGE, "webhook"))
    got = sorted(r.pk for r in invoke(NS(pk=1), case.now))
    assert got == [0, 1, 3], (case.name, got)  # an expired claim counts only where nothing reached a provider


def attention(invoke, case, patch):
    from apps.accounts.models_ip_access import IPAutoBlock
    from apps.apiclients.models import ApiKeyRequest
    from apps.backup.models import BackupArchive
    from apps.backup.models_drill import RestoreDrillReport
    from apps.hosting_requests.models import HostingRequest
    from apps.makerspaces.models import MakerspaceArchiveRequest, SubdomainRequest
    from apps.space_controls.models import SpaceControlState
    from config import control_attention as module
    patch.setattr(module, "_stuck_outbox", lambda now: 0)
    patch.setattr(module, "_optional", lambda app, count: 0)
    for model in (ApiKeyRequest, HostingRequest, MakerspaceArchiveRequest, SubdomainRequest, SpaceControlState):
        table(patch, model)
    since = case.now - module.RECENT
    for step, active, recent in zip(STEPS, AHEAD, (False, True, True)):
        table(patch, IPAutoBlock, row(1, blocked_until=case.now + step))
        table(patch, RestoreDrillReport, row(1, outcome="failed", started_at=since + step))
        table(patch, BackupArchive, row(1, status="failed", created_at=since + step))
        counts = {str(item[0]): item[1] for item in invoke(case.now)}
        assert counts["Networks blocked now"] == int(active), (case.name, step)
        assert counts["Restore drills failed in the last 30 days"] == int(recent), (case.name, step)
        assert counts["Backups failed in the last 30 days"] == int(recent), (case.name, step)


CASES = dict((
    case_of("notifications.member_push_leases", "reclaimable", reclaim),
    case_of("operations.platform_insights_wide", "_posture", posture),
    case_of("operations.platform_overview_ops", "_operations_platform", platform_blocks),
    case_of("operations.reminder_handover", "_locked", locked_step),
    case_of("space_controls.held_notices", "_waiting_deliveries", held),
    ("config/control_attention.py::_rows", callable_case("config/control_attention.py::_rows", attention)),
))
