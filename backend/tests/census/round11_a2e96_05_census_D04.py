"""D04: a phone push whose worker stopped is sent on within six hours of its lease, and held as unknown after."""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.round11_r40a_00_census_D04 import STEPS, Rows, case_of, no_db, nothing, row, table

YOUNG = (False, False, True)  # a lease exactly six hours old is already too old


class _Found(Rows):
    def values_list(self, *names, flat=False):
        values = super().values_list(*names, flat=flat)
        return NS(get=lambda: values[0])


def resumed(invoke, case, patch):
    from apps.integrations import notification_delivery_claim as claiming
    from apps.integrations import push_interrupted as module
    from django.utils import timezone
    no_db(patch)
    patch.setattr(timezone, "now", lambda: case.now)
    patch.setattr(claiming, "lock_delivery_envelopes", nothing)
    for step, young in zip(STEPS, YOUNG):
        lease = case.now - module.RESUME_WITHIN + step

        def push():
            return row(1, makerspace_id=2, channel="native_push", claim_until=lease, push_children=Rows(),
                       historical=False, state="pending", retryable=True, single_route=False, attempt_count=1,
                       ambiguous_count=0, next_attempt_at=None, provider="", provider_id="", last_error="")

        direct = push()
        assert invoke(direct, case.now) is young, (case.name, step)
        assert direct.claim_until == (None if young else lease), (case.name, step)
        # The claim sends it on, or holds it: nothing else decides.
        held = push()
        table(patch, claiming.Delivery, held, kind=_Found)
        claimed = claiming.claim.__wrapped__(1)
        if young:
            assert claimed is held and held.claim_until == case.now + timedelta(minutes=5), (case.name, step)
            assert held.attempt_count == 2, case.name
        else:
            assert claimed is None and (held.state, held.last_error) == ("held", "unknown_provider_outcome"), (
                case.name, step)


CASES = dict((case_of("integrations.push_interrupted", "resume", resumed),))
