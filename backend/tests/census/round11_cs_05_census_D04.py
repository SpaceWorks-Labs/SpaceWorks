"""D04 programme invite quota rolls over at New York midnight (decision 1396)."""
from hashlib import sha256
from types import SimpleNamespace
from unittest.mock import Mock

from tests.census.ad_common_census_D04 import edges, freeze
from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_world import seed_world
from tests.census.scenarios_census_D04 import key


def invite_quota(invoke, case, patch):
    from apps.id_programmes import invites
    from apps.id_programmes.models import IdProgramme, IdProgrammeCard
    from apps.integrations import dispatch_outbox
    from apps.integrations.models import EmailLog
    from apps.organizations.models import Organization, OrganizationMakerspace

    world = seed_world(case.now)
    org = Organization.objects.create(name="Census", slug=world.space.slug)
    OrganizationMakerspace.objects.create(organization=org, makerspace=world.space, relationship="owner")

    def reserve(**kwargs):
        return EmailLog.objects.create(
            makerspace=kwargs["makerspace"], to_email=kwargs["to_email"], status="pending",
            source_kind=kwargs["source_kind"], source_id=kwargs["source_id"],
            source_metadata=kwargs["source_metadata"],
        )

    def deliver(log):  # the mail server's part; the source writes the text and its secret as in a real delivery
        assert invites._may_send(log)
        log.status = "sent"
        log.save(update_fields=["status"])

    dispatch = Mock(side_effect=reserve)
    patch.setattr(dispatch_outbox, "dispatch_email", dispatch)
    patch.setattr("apps.integrations.dispatch._deliver", deliver)
    patch.setattr(invites, "secrets", SimpleNamespace(token_urlsafe=lambda size: "census-invite"))
    expected_digest = sha256(b"id-programme-invite:census-invite").hexdigest()
    for index, (at, expected) in enumerate(zip(edges(case), ("daily_cap", "sent", "sent"), strict=True)):
        programme = IdProgramme.objects.create(
            organization=org, makerspace=world.space, name="Census", slug=f"census-{index}",
            status="active", id_prefix="CENSUS", email_daily_cap=1,
        )
        card = IdProgrammeCard.objects.create(
            programme=programme, makerspace=world.space, name="Census holder", email="invite@example.test",
        )
        logs = EmailLog.objects.filter(makerspace=world.space, source_kind="id_programmes.invite",
                                       source_id=programme.pk).order_by("created_at", "pk")
        previous = EmailLog.objects.create(
            makerspace=world.space, source_kind="id_programmes.invite", source_id=programme.pk,
            to_email="previous@example.test", status="sent",
        )
        EmailLog.objects.filter(pk=previous.pk).update(created_at=case.bounds[0])
        freeze(patch, at)
        dispatch.reset_mock()
        assert invoke(world.space.pk, programme.pk, card.pk) == expected, at
        card.refresh_from_db()
        if expected == "daily_cap":
            dispatch.assert_not_called()
            assert card.invite_digest == ""
            assert [(row.to_email, row.created_at) for row in logs] == [("previous@example.test", case.bounds[0])]
        else:
            assert dispatch.call_count == 1
            assert dispatch.call_args.kwargs["persist_body"] is False
            assert dispatch.call_args.kwargs["reserve_only"] is True
            assert card.invite_digest == expected_digest
            assert [(row.to_email, row.created_at) for row in logs] == [
                ("previous@example.test", case.bounds[0]), ("invite@example.test", at),
            ]


_INVITE = key("id_programmes.invites", "_send_invite")
CASES = {_INVITE: callable_case(_INVITE, invite_quota)}
DATABASE_CASES = set(CASES)

# These functions read no clock any more: they leave the census registry and keep running as ordinary tests
# (test_moved_time_rules_census_D04.py). Where each rule is read now is named beside it.
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/id_programmes/invites.py::_send_invite",  # id_programmes.invites._claim_invite
)}
MOVED_DATABASE = set(MOVED_CASES) & set(globals().get("DATABASE_CASES", ()))
DATABASE_CASES = set(globals().get("DATABASE_CASES", ())) - set(MOVED_CASES)
