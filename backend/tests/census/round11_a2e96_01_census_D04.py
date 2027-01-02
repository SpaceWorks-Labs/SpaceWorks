"""Executable D04 proof: a receipt made due by ``due_at`` is taken by the sweep's claim from that moment on."""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.round11_r40a_00_census_D04 import STEPS, Rows, case_of, no_db, row, table

LATER = timedelta(days=1)


def made_due(invoke, case, patch):
    from django.conf import settings
    from apps.evidence.models import EvidencePhoto
    from apps.makerspaces import storage_reservation_uploads as module
    no_db(patch)
    patch.setattr(settings, "AWS_S3_ENDPOINT_URL", "")
    patch.setattr(module, "_lock_space", lambda pk, **kwargs: "space")
    table(patch, EvidencePhoto)

    class Claimable(Rows):
        def extra(self, select):
            return Rows(*[row(r.pk, claim_version="v") for r in self.rows])

    for step, taken in zip(STEPS, (False, True, True)):  # the sweep comes a second early, on time, a second late
        held = row(1, makerspace_id=2, object_key="k", cleaning=False, next_attempt_at=None, expires_at=case.now + LATER,
                   storage_endpoint="", converted=True, staging_key="s", bucket="b", released=False, final_bucket="b",
                   final_key="f")
        other = row(9, makerspace_id=2, expires_at=case.now + LATER)
        table(patch, module.Reservation, held, other, kind=Claimable)
        invoke(NS(pk=1, makerspace_id=2), case.now)
        assert (held.expires_at, other.expires_at) == (case.now, case.now + LATER), case.name
        claim = module._claim_upload.__wrapped__(1, now=case.now + step, cancel=False)
        assert (claim is not None) is taken, (case.name, step)


CASES = dict((case_of("makerspaces.storage_reservation_uploads", "due_at", made_due),))
