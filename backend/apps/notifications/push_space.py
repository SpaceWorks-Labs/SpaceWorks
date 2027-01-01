"""What a push knows about a device is a row of its space, so the space is held while that row is written.

No provider call belongs inside ``space_held``. A space that takes no writes now refuses the claim, so nothing is sent.
Where it closes while the provider answers, ``settle`` leaves the claim to run out; the sender decides what that means.
"""
from contextlib import contextmanager
import logging

from django.db import transaction
from rest_framework.exceptions import NotFound

from apps.core.lock_order import lock_makerspaces
from apps.tenant_migration.gate_errors import SourceMigrationGateError

logger = logging.getLogger(__name__)
REFUSED = (NotFound, SourceMigrationGateError)


@contextmanager
def space_held(space_id):
    with transaction.atomic():
        lock_makerspaces((space_id,), role="write", serialize=True, pii_tenants=())
        yield


def settle(space_id, write):
    """Run ``write`` with the space held: how many rows changed, and none where the space refuses."""
    try:
        with space_held(space_id):
            return write()
    except REFUSED:
        logger.warning("push_result_not_recorded", extra={"makerspace_id": space_id})
        return 0
