"""Round 25 shard 11 (decisions 627, 760): broadcast undo, readiness stamp and invitation mail on the CX world (``round11_r23_world_cx.cx_world``), New York space, real functions.

* ``services_broadcasts.cancel_locked``  a held "send now" is cancelled IN HOLD while ``now < available_at`` (STRICT: at the instant it is an ordinary cancel); both stamp ``completed_at = now``
* ``programme.readiness.project_readiness``  ``generated_at`` is the clock of the call (the default) or the instant passed in, never a stored value - the only time read of the projection
* ``services_bulk_invites.prepare_invitation``  a queued invitation mail is prepared while ``invite.expires_at > now`` (an invite expiring AT the clock is dead) and ``event.ends_at >= now`` (an event ending
                                          AT the clock still counts), refused (``False``, nothing rendered) beyond either edge
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.round11_r23_07_census_D04 import _legacy_campaign
from tests.census.round11_r23_world_cx_census_D04 import DAY, cx_world, freeze, probes
from tests.census.scenarios_census_D04 import key

_E = "events."


def cancel(scenario, patch):
    from apps.audit.models import AuditLog
    from apps.events.models_broadcasts import EventBroadcast, EventBroadcastPreview
    from apps.events.services_broadcasts import cancel_locked
    with cx_world(scenario, patch) as w:
        for at, in_hold in zip(probes(scenario)[1], (True, False, False), strict=True):
            campaign = _legacy_campaign(w, status="draft")
            preview = EventBroadcastPreview.objects.create(campaign=campaign, created_by=w.actor, content_sha256="a" * 64, revision="r", recipient_count=0)
            EventBroadcast.objects.filter(pk=campaign.pk).update(status="scheduled", render_schema_version=2, available_at=w.end, confirmed_preview=preview, undo_hold=True)
            campaign = EventBroadcast.objects.get(pk=campaign.pk)
            freeze(patch, at)
            cancel_locked(campaign, w.actor)  # the composer command calls it under its own locks; the test transaction stands in for them
            row = EventBroadcast.objects.get(pk=campaign.pk)
            assert (row.status, row.completed_at) == ("cancelled", at), (scenario.name, at)
            action = "event.broadcast_cancelled_in_hold" if in_hold else "event.broadcast.cancelled"
            assert AuditLog.objects.filter(action=action, target_id=str(campaign.pk)).exists(), (scenario.name, at, action)


def readiness(scenario, patch):
    from apps.events.programme.readiness import project_readiness
    with cx_world(scenario, patch) as w:
        for at in probes(scenario)[1]:
            freeze(patch, at)
            assert project_readiness(w.event, actor=w.actor)["generated_at"] == at, (scenario.name, at)
            given = at - timedelta(hours=3)
            assert project_readiness(w.event, actor=w.actor, now=given)["generated_at"] == given, (scenario.name, at)


def prepare_invitation(scenario, patch):
    from apps.events import services_bulk_invites
    from apps.events.invites import code_digest, create_invite
    from apps.events.models import Event
    with cx_world(scenario, patch) as w:
        email = "invitee@example.test"
        Event.objects.filter(pk=w.event.pk).update(is_public=True, status="published", starts_at=w.end - 5 * DAY, ends_at=w.end + 5 * DAY)
        w.event.refresh_from_db()
        freeze(patch, w.end - DAY)
        invite, _ = create_invite(w.event, actor=w.actor, email=email, expires_at=w.end)
        rendered = []
        patch.setattr(services_bulk_invites, "render", lambda log, **kwargs: rendered.append(kwargs))
        log = NS(source_id=invite.pk, makerspace_id=w.space.pk, to_email=email, source_metadata={"actor_id": w.actor.pk})
        assert code_digest(email, "email") == invite.email_digest
        for at, alive in zip(probes(scenario)[1], (True, False, False), strict=True):  # the invite expires AT ``end``
            rendered.clear()
            freeze(patch, at)
            assert services_bulk_invites.prepare_invitation(log) is alive, (scenario.name, at)
            assert bool(rendered) is alive, (scenario.name, at)
        Event.objects.filter(pk=w.event.pk).update(ends_at=w.end)  # the event ends AT ``end``; the invite itself stays valid for a day
        type(invite).objects.filter(pk=invite.pk).update(expires_at=w.end + DAY)
        for at, ongoing in zip(probes(scenario)[1], (True, True, False), strict=True):
            rendered.clear()
            freeze(patch, at)
            assert services_bulk_invites.prepare_invitation(log) is ongoing, (scenario.name, at, "event end")
            assert bool(rendered) is ongoing, (scenario.name, at, "event end")


CASES = {
    key(_E + "services_broadcasts", "cancel_locked"): cancel,
    key(_E + "programme.readiness", "project_readiness"): readiness,
    key(_E + "services_bulk_invites", "prepare_invitation"): prepare_invitation,
}
DATABASE_CASES = set(CASES)
