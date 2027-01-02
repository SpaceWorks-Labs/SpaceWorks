"""D04 proofs for held mail and chat messages (2464), over rows in memory.

* ``reminders_deferred.dispatch``  a held message goes out until 7 days after its release time; at that instant it is dropped
* ``reminders_deferred._digest``  the same limit for a whole daily digest, also for the part over 200 messages

Quiet hours hold a message back only while it is still worth sending: they never keep an outdated one.
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.round11_r40a_00_census_D04 import STEPS, Rows, case_of, freeze, matches, no_db, nothing, row, table

WEEK = timedelta(days=7)
DROPPED = ("skipped", "expired_before_release")
# The release time lies a week ago, moved by each step: just over a week, exactly a week, just under.
LIMITS = tuple(zip(STEPS, (True, True, False)))


class Live(Rows):
    """Like a queryset, asks again on every use: a row that no longer matches is not found a second time."""

    wanted = ()

    @property
    def rows(self):
        return [r for r in self.found if all(matches(r, c) for c in self.wanted)]

    @rows.setter
    def rows(self, rows):
        self.found = rows

    def _like(self, rows):
        made = super()._like(rows)
        made.wanted = self.wanted
        return made

    def filter(self, *conditions, **lookups):
        made = self._like(self.rows)
        made.wanted = (*self.wanted, *conditions, *lookups.items())
        return made


def _module(case, patch, quiet, deferred):
    from apps.integrations import delivery_sources, quiet_hours, reminders_deferred as module, timing_dispatch
    no_db(patch)
    freeze(case, patch)
    for name in ("lease_save", "enter_pii_fence", "lock_notification_makerspaces"):
        patch.setattr(module, name, nothing)
    patch.setattr(module, "_allowed", lambda log, space: True)
    patch.setattr(module, "feature_enabled_servable_ids", lambda ids, feature: set(ids))
    patch.setattr(delivery_sources, "prepare", lambda log: True)
    patch.setattr(quiet_hours, "quiet_until", lambda space, channel, now: now + timedelta(hours=8) if quiet else None)
    patch.setattr(timing_dispatch, "defer_log", lambda log, **kwargs: deferred.append(log.pk) or True)
    return module


def _log(pk, error, *, space=7, recipient=3):
    return row(pk, makerspace_id=space, recipient_id=recipient, status="pending", error=error, channel="telegram",
               feature="bookings", stream="bookings", event="created", audience="requester", source_kind="")


def held_message(invoke, case, patch):
    from apps.integrations import dispatch as mail, dispatch_channels as chat
    for quiet in (False, True):
        sent, deferred = [], []
        module = _module(case, patch, quiet, deferred)

        def deliver(log):
            sent.append(log.pk)
            log.status = "sent"

        patch.setattr(mail, "_deliver", deliver)
        patch.setattr(chat, "_deliver_notification", deliver)
        for kind, model in (("email", module.EmailLog), ("chat", module.NotificationDeliveryLog)):
            for step, outdated in LIMITS:
                sent.clear(), deferred.clear()
                log = _log(1, f"deferred:{kind}:then")
                table(patch, model, log, _log(2, f"deferred:{kind}:then"))
                held = NS(kind="deferred", subject=f"{kind}:1:then", due_at=case.now - WEEK + step)
                invoke(NS(pk=7), held, None, case.now, None)
                seen = (case.name, kind, quiet, step)
                assert (sent, deferred) == ([1] if not outdated and not quiet else [],
                                            [1] if not outdated and quiet else []), seen
                assert ((log.status, log.error) == DROPPED) is outdated, seen


def held_digest(invoke, case, patch):
    from apps.integrations import dispatch as mail
    from apps.operations import reminder_services
    for quiet in (False, True):
        deferred, summaries, tails = [], [], []
        module = _module(case, patch, quiet, deferred)
        patch.setattr(module, "recipient_address", lambda log: "member@example.test")
        patch.setattr(module, "content", lambda log: NS(subject="Title", text_body="Text"))
        patch.setattr(mail, "dispatch_email", lambda **kwargs: summaries.append(
            kwargs["source_metadata"]["entries"]) or NS(status="pending"))
        patch.setattr(reminder_services, "schedule_reminders", lambda **kwargs: tails.append(kwargs["due_at"]))
        for step, outdated in LIMITS:
            deferred.clear(), summaries.clear(), tails.clear()
            due_at = case.now - WEEK + step
            mine = [_log(pk, "deferred:digest:then") for pk in range(1, 202)]  # one more than a batch takes
            others = [_log(301, "deferred:digest:then", space=8), _log(302, "deferred:digest:then", recipient=4)]
            table(patch, module.EmailLog, *mine, *others, kind=Live)
            invoke(NS(pk=7, name="Space"), NS(subject="digest:3:then", due_at=due_at), case.now)
            seen = (case.name, quiet, step)
            assert {log.status for log in others} == {"pending"}, seen
            states = {(log.status, log.error) for log in mine[:200]}
            if outdated:  # dropped in quiet hours too, and the rest keeps its release time, so it is dropped as well
                assert (states, summaries, deferred, tails) == ({DROPPED}, [], [], [due_at]), seen
            elif quiet:
                assert (summaries, deferred, tails) == ([], list(range(1, 202)), []), seen
            else:
                assert states == {("skipped", "included_in_daily_digest")}, seen
                assert (summaries, deferred, tails) == ([list(range(1, 201))], [], [case.now]), seen


CASES = dict((
    case_of("integrations.reminders_deferred", "dispatch", held_message),
    case_of("integrations.reminders_deferred", "_digest", held_digest),
))
