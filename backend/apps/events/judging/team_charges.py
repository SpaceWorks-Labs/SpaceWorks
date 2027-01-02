"""Hack-money G15: staff see teams whose team charge was never raised, and raise it now.

The charge is normally raised by a post-commit signal when a team is confirmed; if that signal
fails it only logs. This is the staff work list for those teams and the idempotent retry.
Raising records a debt on the leader (C-39); it never moves money.
"""

from apps.events import unit_scope

from .boundary import command, mutation
from .serializers import validated
from .serializers_money import TeamChargeActionInput


def _require(event):
    from .feature import PAID_TEAMS, require_capability
    require_capability(event, PAID_TEAMS)


def missing(event_id, *, actor):
    from .api_common import admin_event_for
    from apps.events.hackathons.team_payments import charges_to_close, missing_charges, team_fee
    from .options import currency
    event = admin_event_for(actor, event_id)
    _require(event)
    amount, money = team_fee(event), currency(event.makerspace)
    rows = [{"team_id": team.pk, "team_name": team.name, "leader_id": team.leader_id, "amount": amount,
             "currency": money, "required_action": "raise"} for team in missing_charges(event)]
    rows.extend({"team_id": team.pk, "team_name": team.name, "leader_id": team.leader_id, "amount": payment.amount,
                 "currency": payment.currency, "required_action": "close"} for team, payment in charges_to_close(event))
    allowed = unit_scope.allowed_ids(actor, event.makerspace_id)
    if allowed is not None:  # the leader owes the money, and money stays in the unit (decision 2237)
        rows = [row for row in rows if row["leader_id"] in allowed]
    from .people_names import with_people
    return with_people(rows, actor=actor, event=event, fields={"leader_id": "leader_name"})


def projection(team_id, payment):
    return {"team_id": team_id, "payment_id": payment.pk if payment else None,
            "status": payment.status if payment else "not_required",
            "amount": payment.amount if payment else None, "currency": payment.currency if payment else ""}


def raise_now(event_id, team_id, *, actor, data):
    values = validated(TeamChargeActionInput, data)
    with mutation(event_id, actor, capability_command="judging.team_charges.raise_now", capability_context={'data': data}) as (event, _):
        _require(event)
        from apps.events.models import HackathonTeam
        unit_scope.require(actor, event.makerspace_id, HackathonTeam.objects.filter(
            pk=team_id, event=event).values_list("leader_id", flat=True).first())

        def run():
            from apps.events.hackathons.team_payments import raise_missing, retry_close
            action = retry_close if values.get("action") == "close" else raise_missing
            return projection(team_id, action(event, team_id, actor))
        return command(event, actor, values, path=f"team-charges/{team_id}/raise", run=run)
