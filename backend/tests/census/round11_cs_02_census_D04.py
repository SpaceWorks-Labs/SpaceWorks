"""D04 Wallet expiry and pending-void sweep boundaries (decision 1396)."""
import hashlib
import json

from tests.census.ad_common_census_D04 import DAY, edges, freeze
from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_world import seed_world
from tests.census.round11_cs_01_census_D04 import member_card
from tests.census.scenarios_census_D04 import key


def digest(space, *, valid_until, standing, plan):
    content = {
        "issuer": space.name, "name": "Wallet holder", "number": "W-1",
        "label": "Plan", "label_value": plan, "valid_until": valid_until,
        "qr": "", "standing": standing,
    }
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


def sweep_wallet(invoke, case, patch):
    from apps.audit.models import AuditLog
    from apps.card_designs.models import WalletPass
    from apps.card_designs.wallet import apple_push
    from apps.makerspaces.models import MembershipPlan, MembershipTerm

    world = seed_world(case.now)
    end = case.bounds[1]
    plan = MembershipPlan.objects.create(makerspace=world.space, name="Census", interval="monthly")
    card = member_card(world, "Wallet holder", 1)
    card.number_text = "W-1"
    card.save(update_fields=["number_text"])
    MembershipTerm.objects.create(membership=card.membership, plan=plan, starts_at=end - DAY, ends_at=end)
    row = WalletPass.objects.create(makerspace=world.space, member_card=card, platform="apple",
                                    serial=world.space.slug, auth_token_digest="0" * 64)
    sent = []
    patch.setattr(apple_push, "notify", lambda wallet_pass: sent.append(wallet_pass.pk) or 1)

    expiry_day = case.date + DAY
    valid = digest(world.space, valid_until=f"{expiry_day.day} {expiry_day:%b %Y}",
                   standing="valid", plan=plan.name)
    expired = digest(world.space, valid_until="Expired", standing="expired", plan="")
    expected = [(0, 1, valid, []), (1, 2, expired, [row.pk]), (0, 2, expired, [row.pk])]
    for at, (count, generation, content, pushes) in zip(edges(case), expected, strict=True):
        freeze(patch, at)
        assert invoke(limit=10) == count, at
        row.refresh_from_db()
        assert (row.generation, row.content_digest, row.last_updated_at, sent) == (generation, content, at, pushes), at
    assert list(AuditLog.objects.filter(makerspace=world.space, action="wallet_pass.updated",
                                       target_id=str(row.pk)).values_list("meta", flat=True)) == [
        {"pass_id": row.pk, "platform": "apple"},
    ]

    # A void needs one last push only when its last delivery predates the void marker.
    freeze(patch, end + DAY)
    for last_update, count in zip(edges(case), (1, 0, 0), strict=True):
        WalletPass.objects.filter(pk=row.pk).update(voided_at=end, last_updated_at=last_update, generation=2)
        sent.clear()
        assert invoke(limit=10) == count, last_update
        row.refresh_from_db()
        assert (row.generation, row.last_updated_at, sent) == (
            2 + count, end + DAY if count else last_update, [row.pk] if count else [],
        ), last_update


_SWEEP = key("card_designs.wallet.service", "sweep_changed")
_REFRESH = key("card_designs.wallet.service", "_refresh_pass")
_PROOF = callable_case(_SWEEP, sweep_wallet)
CASES = {_SWEEP: _PROOF, _REFRESH: _PROOF}
DATABASE_CASES = set(CASES)

# These functions read no clock any more: they leave the census registry and keep running as ordinary tests
# (test_moved_time_rules_census_D04.py). Where each rule is read now is named beside it.
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/card_designs/wallet/service.py::_refresh_pass",  # wallet.service._due_passes and _sweep_pass
)}
MOVED_DATABASE = set(MOVED_CASES) & set(globals().get("DATABASE_CASES", ()))
DATABASE_CASES = set(globals().get("DATABASE_CASES", ())) - set(MOVED_CASES)
