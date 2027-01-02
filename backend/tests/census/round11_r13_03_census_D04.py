"""Round 13 shard 03 (decisions 832, 898): storage-journal sweeps and media-grant cleanup - stored-instant ``liveness`` rows.

Same probe clocks and tenant-per-check discipline as shard 01; the object-storage worker of a sweep is a recorder (shard 02's oracle: WHICH rows reach the worker):

* ``public_page_asset_cleanup.sweep``  a pending cleanup journal row reaches ``clean_object`` once ``due_at <= now`` (inclusive)
* ``storage_reservation_cleanup.sweep``  an upload reservation reaches ``cleanup`` once ``expires_at <= now`` (inclusive)
"""
from tests.census.round11_r13_02_census_D04 import _swept
from tests.census.round11_r5_world_census_D04 import liveness, make
from tests.census.round11_r8_world_census_D04 import ZERO
from tests.census.scenarios_census_D04 import key

_JOB = make("apps.makerspaces.models_page_cleanup.PublicPageObjectCleanup", "due_at", owner_kind="makerspace",
            owner_id=lambda tenant, value: tenant.space.pk, page_id=1)
def _endpoint(tenant, value):  # the sweep only takes receipts written on the endpoint it can reach
    from django.conf import settings
    return settings.AWS_S3_ENDPOINT_URL or ""


_RESERVATION = make("apps.makerspaces.models_storage_reservations.StorageQuotaReservation", "expires_at", kind="census",
                    storage_endpoint=_endpoint)



_P, _R = "makerspaces.public_page_asset_cleanup", "makerspaces.storage_reservation_cleanup"
CASES = {
    key(_P, "sweep"): liveness(key(_P, "sweep"), ((_JOB, "due_lte", ZERO),),
                               _swept("apps.makerspaces.public_page_asset_cleanup.clean_object"), scoped=False, per_probe=True),
    key(_R, "sweep"): liveness(key(_R, "sweep"), ((_RESERVATION, "due_lte", ZERO),),
                               _swept("apps.makerspaces.storage_reservation_cleanup.cleanup"), scoped=False, per_probe=True),
}
DATABASE_CASES = set(CASES)
