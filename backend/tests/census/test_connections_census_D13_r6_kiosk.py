"""Round 6, held cell 26: the kiosk registry's evidence_uploads / scanner / self_checkout / kiosk reads.

Both consumers of the operation registry run for real: the live-lease re-check (`ReplayIdentity.live`) and the
online command route (`capabilities_live` via `_authorize`). Core modules have no tenant-off state, so their cases
prove the reads execute with the exact outcome and that uninstalling them is refused; the feature upstreams are
flipped through the audited settings writer.
"""
import pytest

from apps.accounts import rbac
from apps.boxes.models import QrCode
from apps.hardware_requests.kiosk_command_policy import OPERATIONS
from apps.hardware_requests.replay_failures import ReplayFailure
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.support_r6_census_D13 import settings_client
from tests.census.switches_census_D13 import CORE, set_feature
from tests.hardware_requests.replay_helpers import identity, replay_env  # noqa: F401
from tests.hardware_requests.test_kiosk_online import command, kiosk_settings, kiosk_space, leased, make_staff  # noqa: F401
from tests.return_helpers import make_product

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_guest_handover, pytest.mark.area_devices,
              pytest.mark.area_evidence_uploads]
CASES = [(kind, upstream) for kind, operation in sorted(OPERATIONS.items())
         for upstream in (*operation.modules, *('feature:' + key for key in operation.features))
         if upstream != 'request_workflow']


@pytest.mark.parametrize('kind,upstream', CASES, ids=[f'{kind}>{upstream}' for kind, upstream in CASES])
def test_live_lease_recheck_reads_each_registry_switch(replay_env, kind, upstream):  # noqa: F811
    env = replay_env
    settings_client(env.space)
    operation = OPERATIONS[kind]
    holder = identity(env)
    # Independent of the reader: what the lease and the operator's current RBAC allow for this kind.
    granted = set(env.lease.allowed_actions) & set(rbac.effective_actions(env.user, env.space.pk))
    on = 'live' if operation.actions <= granted and env.station.kind in operation.station_kinds else 'permission_revoked'

    def read():
        try:
            station, lease, user = holder.live(kind)
        except ReplayFailure as failure:
            return failure.code
        assert (station.pk, lease.pk, user.pk) == (env.station.pk, env.lease.pk, env.user.pk)
        return 'live'

    is_feature = upstream.startswith('feature:')
    off = 'feature_disabled' if is_feature else on
    if not is_feature:
        assert upstream in CORE, 'only core modules are read here; a tenant module would need its own off outcome'
    reader_cycle(env.space, upstream, read, expected_on=on, expected_off=off,
                 readers={('apps/hardware_requests/replay_authorization.py', 'ReplayIdentity.live')})


def _body(response):
    return (response.status_code, dict(response.data))


def test_online_command_route_refuses_direct_operations_with_self_checkout_off_and_restores_them():
    space = kiosk_space('d13-r6-kiosk')
    settings_client(space)
    staff = make_staff(space)
    client, token, headers, _station = leased(space, staff)
    product = make_product(space)
    qr = QrCode.objects.create(makerspace=space, target_type=QrCode.TargetType.PRODUCT, target_id=product.pk)
    payload = {'loan_id': 1, 'evidence_id': 1, 'notes': 'n', 'resolutions': [{'item_id': 1, 'returned': 1}]}
    refusal = (404, {'detail': 'This kiosk operation is turned off for this makerspace.',
                     'code': 'feature_disabled', 'feature': 'kiosk_operation'})
    assert _body(command(client, token, headers, 'resolve_qr', {'payload': qr.payload}))[0] == 200
    assert _body(command(client, token, headers, 'direct_return', payload)) != refusal
    set_feature(space, 'inventory.self_checkout', on=False)
    assert _body(command(client, token, headers, 'direct_return', payload)) == refusal
    handout = {'borrower_id': staff.pk, 'evidence_id': 1, 'qr_payloads': [qr.payload]}  # the handout payload shape
    assert _body(command(client, token, headers, 'direct_handout', handout)) == refusal
    # Reviewed and scan operations never read the self-checkout switch.
    assert _body(command(client, token, headers, 'resolve_qr', {'payload': qr.payload}))[0] == 200
    set_feature(space, 'inventory.self_checkout', on=True)
    assert _body(command(client, token, headers, 'direct_return', payload)) != refusal
