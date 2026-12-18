"""Round 11 lane qz (decision 760), shape "space-control stamps and windows" (superadmin services).

Stamp rows (``suspend``, ``set_read_only``, ``announcements.create/cancel``, ``send_due_emails``) record the exact
clock instant, never a day; window rows (``held_mail_ids``, ``notices_for``) select by a stored instant: a held
mail is released once ``email_retry_at <= now`` (inclusive), an announcement is shown strictly before ``ends_at``.
The clock is frozen at ``end - 1us``, ``end`` and ``end + 1us`` of the scenario's New York day. Outbound mail and
notices are stubbed because only the stored instant is under test.
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.adapters.d04_probes import Entry, register
from tests.census.adapters.d04_world import seed_world

OK, NO, ALWAYS = "ok", "refused", ("ok", "ok", "ok")


def superadmin():
    from apps.accounts.models import User
    from tests.return_helpers import make_user
    return make_user("qz-root-" + uuid4().hex[:8], role=User.Role.SUPERADMIN,
                     access_status=User.AccessStatus.ACTIVE, is_staff=True)


def state_model():
    from apps.space_controls.models import SpaceControlState
    return SpaceControlState


def announcement_model():
    from apps.space_controls.models import PlatformAnnouncement
    return PlatformAnnouncement


def prepare(case):
    world = seed_world(case.now)
    return NS(case=case, start=case.bounds[0], end=case.bounds[1], world=world, space=world.space,
              actor=superadmin(), patch=None)


def reset_state(ctx):
    from apps.makerspaces.models import Makerspace
    Makerspace.objects.filter(pk=ctx.space.pk).update(lifecycle_state="active")
    state_model().objects.filter(makerspace=ctx.space).delete()
    announcement_model().objects.all().delete()


def quiet(ctx):
    from apps.space_controls import notifications
    ctx.patch.setattr(notifications, "notify", lambda *args, **kwargs: None)


def suspend(invoke, ctx, at):
    quiet(ctx)
    return invoke(ctx.actor, ctx.space.pk, "Census pause for the boundary proof")


def suspend_after(ctx, at, outcome, value):
    assert state_model().objects.get(makerspace=ctx.space).suspended_at == at, at


def read_only(invoke, ctx, at):
    quiet(ctx)
    return invoke(ctx.actor, ctx.space.pk, "Census read-only for the boundary proof")


def read_only_after(ctx, at, outcome, value):
    assert state_model().objects.get(makerspace=ctx.space).read_only_at == at, at


def create_announcement(invoke, ctx, at):
    return invoke(ctx.actor, {"audience": "all_spaces", "title": "Census", "body": "Body", "severity": "info"})


def create_after(ctx, at, outcome, value):
    assert value.starts_at == at and announcement_model().objects.get(pk=value.pk).starts_at == at, at


def cancel_announcement(invoke, ctx, at):
    row = announcement_model().objects.create(title="Census", body="Body", starts_at=ctx.start)
    return invoke(ctx.actor, row.pk)


def cancel_after(ctx, at, outcome, value):
    assert value.cancelled_at == at, at


def due_emails(invoke, ctx, at):
    from apps.integrations import dispatch
    ctx.patch.setattr(dispatch, "dispatch_email", lambda **kwargs: NS(status="sent"))
    announcement_model().objects.create(title="Census", body="Body", starts_at=ctx.end, send_email=True)
    result = invoke(now=at)
    return NO if result == {"announcements": 0} else result


def due_emails_after(ctx, at, outcome, value):
    sent = announcement_model().objects.get().email_sent_at
    assert sent == (at if outcome == OK else None), at


def held_mail(invoke, ctx, at):
    from apps.integrations.models import EmailLog
    row = EmailLog.objects.create(makerspace=ctx.space, to_email="held@example.test", subject="Held",
                                  status=EmailLog.Status.PENDING, email_retryable=True, email_retry_at=ctx.end)
    ids = invoke(ctx.space.pk, now=at)
    assert ids in ([], [row.pk]), at
    return NO if not ids else ids


def clear_mail(ctx):
    from apps.integrations.models import EmailLog
    EmailLog.objects.filter(makerspace=ctx.space).delete()


def notices(invoke, ctx, at):
    announcement_model().objects.create(title="Census", body="Body", starts_at=ctx.start, ends_at=ctx.end)
    shown = invoke(ctx.actor, now=at)["announcements"]
    return NO if not shown else shown


def schedule(invoke, ctx, at):
    from apps.space_controls import schedule_mail
    ctx.patch.setattr(schedule_mail, "schedule_set_mail", lambda *args, **kwargs: None)
    return invoke(ctx.actor, ctx.space.pk, archive_on=ctx.end)


def schedule_after(ctx, at, outcome, value):
    state = state_model().objects.filter(makerspace=ctx.space).first()
    got = (None, None) if state is None else (state.archive_on, state.scheduled_at)
    assert got == ((ctx.end, at) if outcome == OK else (None, None)), at


def decide(invoke, ctx, at):
    from apps.tenant_migration import selfhost_move_notifications as notices
    from apps.tenant_migration.models_selfhost_move import SelfHostMoveRequest
    ctx.patch.setattr(notices, "notify_status", lambda move: None)
    SelfHostMoveRequest.objects.filter(makerspace=ctx.space).delete()  # one open move per space
    move = SelfHostMoveRequest.objects.create(makerspace=ctx.space)
    return invoke(ctx.actor, move, approve=True)


def decide_after(ctx, at, outcome, value):
    assert value.decided_at == at and value.status == "approved", at


def table():
    from rest_framework.exceptions import ValidationError
    return (
        Entry("space_controls.services_schedule", "schedule", prepare, reset_state, schedule, (OK, NO, NO),
              (ValidationError,), after=schedule_after),
        Entry("tenant_migration.selfhost_move", "decide", prepare, reset_state, decide, ALWAYS, (),
              after=decide_after),
        Entry("space_controls.services_access", "suspend", prepare, reset_state, suspend, ALWAYS, (),
              after=suspend_after),
        Entry("space_controls.services_access", "set_read_only", prepare, reset_state, read_only, ALWAYS, (),
              after=read_only_after),
        Entry("space_controls.announcements", "create", prepare, reset_state, create_announcement, ALWAYS, (),
              after=create_after),
        Entry("space_controls.announcements", "cancel", prepare, reset_state, cancel_announcement, ALWAYS, (),
              after=cancel_after),
        Entry("space_controls.announcements", "send_due_emails", prepare, reset_state, due_emails, (NO, OK, OK), (),
              refused_value=NO, after=due_emails_after),
        Entry("space_controls.held_mail", "held_mail_ids", prepare, clear_mail, held_mail, (NO, OK, OK), (), refused_value=NO),
        Entry("space_controls.notices", "notices_for", prepare, reset_state, notices, (OK, NO, NO), (), refused_value=NO),
    )


CASES, DATABASE_CASES = register(table())
