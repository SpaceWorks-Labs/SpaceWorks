"""D04 member-broadcast replay requires an equal recorded segment inside ten minutes."""
from datetime import timedelta
from unittest.mock import Mock

from tests.census.ad_common_census_D04 import DAY, edges, freeze
from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_world import seed_world
from tests.census.round11_cs_01_census_D04 import community_member
from tests.census.scenarios_census_D04 import key


def broadcast_replay(invoke, case, patch):
    from apps.audit import services as audit
    from apps.audit.models import AuditLog
    from apps.makerspaces import notifications_p2_broadcasts
    from apps.makerspaces.models import MembershipPlan, MembershipTerm
    from apps.notifications.models_broadcasts import MemberBroadcast

    world = seed_world(case.now)
    member = community_member(world, "Recipient")
    end = case.bounds[1]
    plan = MembershipPlan.objects.create(makerspace=world.space, name="Census", interval="monthly")
    MembershipTerm.objects.create(membership=member, plan=plan, starts_at=end - DAY, ends_at=end + DAY)
    fanout = Mock()
    patch.setattr(notifications_p2_broadcasts, "notify_broadcast", fanout)

    rows = MemberBroadcast.objects.filter(makerspace=world.space, created_by=world.actor)
    audits = AuditLog.objects.filter(makerspace=world.space, actor=world.actor,
                                     action="notification.broadcast_created",
                                     target_type="notifications.memberbroadcast")
    before, at_limit, after = edges(case)
    band = end - timedelta(minutes=10)
    cases = (
        (before, {"status": "active"}, {"status": "active"}, True),
        (at_limit, {"status": "active"}, {"status": "active"}, False),
        (after, {"status": "active"}, {"status": "active"}, False),
        (before, {"status": "active"}, {}, False),
        (before, None, {}, False),
    )
    for index, (at, recorded, requested, replay) in enumerate(cases):
        title, body = f"Census broadcast {index}", "Census body"
        freeze(patch, band)
        fanout.reset_mock()
        if recorded is None:
            prior = MemberBroadcast.objects.create(makerspace=world.space, created_by=world.actor,
                                                   title=title, body=body)
            audit.record(world.actor, "notification.broadcast_created", makerspace=world.space,
                         target=prior, meta={"recipient_count": 1})
        else:
            prior, count, was_replay = invoke(
                world.space, actor=world.actor, title=title, body=body, include_replay=True, **recorded,
            )
            assert (count, was_replay) == (1, False)
            fanout.assert_called_once_with(prior, user_id=member.user_id, segment=recorded)
        assert prior.created_at == band
        old_ids = set(rows.values_list("pk", flat=True))
        old_audits = set(audits.values_list("pk", flat=True))

        freeze(patch, at)
        fanout.reset_mock()
        result, count, was_replay = invoke(
            world.space, actor=world.actor, title=title, body=body, include_replay=True, **requested,
        )
        assert (count, was_replay) == (1, replay), (at, recorded, requested)
        if replay:
            assert result.pk == prior.pk
            assert set(rows.values_list("pk", flat=True)) == old_ids
            assert set(audits.values_list("pk", flat=True)) == old_audits
            fanout.assert_not_called()
        else:
            assert result.pk not in old_ids
            assert set(rows.values_list("pk", flat=True)) == old_ids | {result.pk}
            assert (result.created_at, result.title, result.body) == (at, title, body)
            entry = audits.get(target_id=str(result.pk))
            assert entry.meta == {"recipient_count": 1, "segment": requested}
            assert set(audits.values_list("pk", flat=True)) == old_audits | {entry.pk}
            fanout.assert_called_once_with(result, user_id=member.user_id, segment=requested)


_BROADCAST = key("notifications.broadcasts", "send_broadcast")
CASES = {_BROADCAST: callable_case(_BROADCAST, broadcast_replay)}
DATABASE_CASES = set(CASES)
