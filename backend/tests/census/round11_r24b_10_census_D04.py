"""Round 24B shard 10 (decisions 627, 760, 996): kiosk replay claims and loan waitlist closures stamp the call instant.

* ``replay_claims.complete_locked``   ``completed_at`` of the finished replay command;  ``replay_claims.release``  ``updated_at`` of the released claim
* ``waitlist._release``               ``closed_at`` of a lapsed / cancelled entry;  ``waitlist.convert_claim``  ``closed_at`` of the entry the request fulfils
"""
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r24b_world_census_D04 import edges, fill, freeze, key, mk_world, reread, stamps
from tests.census.round11_r8_world_census_D04 import new_user, product_of

_CMD = "apps.hardware_requests.models_replay.ReplayCommand"
_ENTRY = "apps.hardware_requests.models_loans.LoanWaitlistEntry"


def command(state):
    def build(case, end):
        from apps.hardware_requests.models_replay import ReplayCommand
        world = mk_world(case)
        return fill(ReplayCommand, world.ctx, makerspace=world.space, state=state, sequence=1, operation_version=1, claim_token=uuid4() if state == "claimed" else None,
                    claimed_at=case.now if state == "claimed" else None)
    return build


def entry(status):
    def build(case, end):
        from apps.hardware_requests.models_loans import LoanWaitlistEntry
        world = mk_world(case)
        row = LoanWaitlistEntry.objects.create(makerspace=world.space, product=product_of(NS(world=world.base)), user=new_user(), quantity=1, status=status)
        if status == "claimed":
            from apps.hardware_requests.models import HardwareRequest
            row.request = fill(HardwareRequest, world.ctx, makerspace=world.space, requester=world.member)
            row.save(update_fields=["request"])
        return row
    return build


def _quiet(case, patch):
    from apps.hardware_requests import waitlist
    patch.setattr(waitlist.availability, "release_waitlist_hold", lambda product_id, quantity: None)


def release_claim(invoke, case, patch):
    from apps.hardware_requests.models_replay import ReplayCommand
    end, probes = edges(case)
    for at in probes:
        row = command("claimed")(case, end)
        freeze(patch, at)
        assert invoke(row.pk, row.claim_token) == 1, (case.name, at)
        moved = ReplayCommand.objects.get(pk=row.pk)
        assert moved.state == ReplayCommand.State.PREPARED and moved.updated_at == at, (case.name, at)


def convert(invoke, case, patch):
    from apps.hardware_requests.models_loans import LoanWaitlistEntry
    end, probes = edges(case)
    _quiet(case, patch)
    for at in probes:
        row = entry("claimed")(case, end)
        freeze(patch, at)
        assert invoke(row.request).pk == row.pk, (case.name, at)
        moved = LoanWaitlistEntry.objects.get(pk=row.pk)
        assert moved.status == LoanWaitlistEntry.Status.FULFILLED and moved.closed_at == at, (case.name, at)


_RC, _WL = "hardware_requests.replay_claims", "hardware_requests.waitlist"
CASES = {
    key(_RC, "complete_locked"): stamps(key(_RC, "complete_locked"), command("claimed"), lambda invoke, row, at: invoke(row), reread(_CMD, "completed_at")),
    key(_RC, "release"): callable_case(key(_RC, "release"), release_claim),
    key(_WL, "_release"): stamps(key(_WL, "_release"), entry("waiting"), lambda invoke, row, at: invoke(row, "lapsed"), reread(_ENTRY, "closed_at"), setup=_quiet),
    key(_WL, "convert_claim"): callable_case(key(_WL, "convert_claim"), convert),
}
DATABASE_CASES = set(CASES)
