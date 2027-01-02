"""D04 proof for a batch photo whose deletion failed: the sweep takes its receipt from that very moment, not before."""
from datetime import timedelta

from tests.census.round11_r40a_00_census_D04 import EDGE, ZERO, case_of, freeze
from tests.census.round11_r40b_05_census_D04 import _claim_world, _reservation

SECOND, WEEK = timedelta(seconds=1), timedelta(days=7)
FILE = "card-photo-batches/2/photo"


def refused_deletion(invoke, case, patch):
    from django.conf import settings
    from apps.evidence import storage
    from apps.makerspaces import storage_reservation_cleanup, storage_reservations
    freeze(case, patch)
    patch.setattr(settings, "AWS_S3_ENDPOINT_URL", "")

    def refuse(*args, **kwargs):
        raise storage.StorageUnavailable("no answer")

    def world(claimed):
        """``claimed``: the store refuses after the claim. Otherwise the clean-up fails before it claims anything."""
        held = _reservation(case, case.now + WEEK)
        held.object_key, held.converted = FILE, False
        module = _claim_world(case, patch, held)
        patch.setattr(storage, "_client", refuse)
        patch.setattr(storage_reservations, "claimed_receipt", lambda receipt, version: held)
        patch.setattr(storage_reservation_cleanup, "cleanup", real if claimed else refuse)
        return module, held
    real = storage_reservation_cleanup.cleanup
    for claimed in (True, False):
        for step, taken in ((-SECOND, False), (-EDGE, False), (ZERO, True), (EDGE, True), (SECOND, True)):
            module, held = world(claimed)
            assert module._claim_upload(1, now=case.now + step, cancel=False) is None, (case.name, "before the discard")
            assert invoke(FILE) is False
            assert (held.expires_at, held.cleaning, held.converted) == (case.now, claimed, False), (case.name, claimed)
            claim = module._claim_upload(1, now=case.now + step, cancel=False)
            assert (claim is not None) is taken, (case.name, claimed, step)
    assert invoke("card-photo-batches/2/unknown") is False  # no receipt: nothing to date, the item keeps its name


CASES = dict((case_of("card_designs.photo_batch_files", "discard_file", refused_deletion),))
