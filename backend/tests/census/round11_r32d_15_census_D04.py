"""Round 32 lane D shard 15 (decisions 627, 760, 1016): the staff notice board history (persisted world of ``tests/comp4/test_notice_board.py``, routed request), real function bodies.

``notifications.views_notices.StaffNoticeListView.get`` filters one notice by ``status`` against the request instant ``now``, all on the notice's own stored instants (no local-day rule):

* ``scheduled``  ``starts_at > now`` (a notice starting AT now is already live)
* ``live``       ``starts_at <= now`` and ``ends_at > now`` (a notice ending AT now is over)
* ``ended``      ``starts_at <= now`` and ``ends_at <= now``
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.ad_common_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def notices(case, patch):
    from apps.notifications.models_notices import SpaceNotice
    from tests.accounts.account_factories import make_staff
    from tests.comp4.test_notice_board import admin_url
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
    from tests.return_helpers import authenticated_client
    space = live_space("r32d-notice-" + uuid4().hex[:8], MODULE_KEYS)
    client = authenticated_client(make_staff(space, username="r32d-notice-admin-" + uuid4().hex[:6]))
    ends = case.bounds[1]
    starts = ends - timedelta(hours=1)
    row = SpaceNotice.objects.create(makerspace=space, title="Probe", starts_at=starts, ends_at=ends)

    def listed(status, at):
        freeze(patch, at)
        answer = client.get(admin_url(space), {"status": status})
        assert answer.status_code == 200, (case.name, status, at, answer.content)
        return row.pk in [item["id"] for item in answer.data["results"]]
    for status, probes in (
        ("scheduled", ((starts - EDGE, True), (starts, False), (ends, False))),
        ("live", ((starts - EDGE, False), (starts, True), (ends - EDGE, True), (ends, False))),
        ("ended", ((starts, False), (ends - EDGE, False), (ends, True), (ends + EDGE, True))),
    ):
        for at, expected in probes:
            assert listed(status, at) is expected, (case.name, status, at)


CASES = {key("notifications.views_notices", "StaffNoticeListView.get"): notices}
DATABASE_CASES = set(CASES)
