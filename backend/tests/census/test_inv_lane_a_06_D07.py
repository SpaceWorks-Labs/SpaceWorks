"""D07 inventory lane A: signed-credential routes, executed (decision 1081, items 1 and 3).

* `booking-integration/*`: an API client (HMAC, the production middleware, the helper of tests/bookings) reads ONE id of its own
  space (200), then the same id of ANOTHER space and a missing id: the same typed 404, status and body.
* `data-export-download` (AllowAny, the signed one-use link): the token is minted by the production service
  (`issue_download_token`). The home link downloads; the home token on a FOREIGN or a MISSING job id, and an UNKNOWN token on the
  home job, are all refused 404, nothing is consumed and no row changes.
Pins: kind `lane_signed` of inv_pins_lane_a_D07.json (recorder in inv_lane_a_03_D07); one case per slot (no transport axis)."""
import io
from uuid import UUID, uuid4

import pytest

from tests.bookings.integration_read_helpers import PREFIX, read_world, signed  # noqa: F401  (fixture)
from tests.census.inv_lane_a_03_D07 import SIGNED, pinned
from tests.census.inv_pins_D07 import case_id, qualifying
from tests.census.inventory_census_D07 import MISSING, operations

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.inv_lane_a_signed]
BOOKING_ROUTES = (("integration-booking-resource-detail", "resources/{}/", "other", "resource"),
                  ("integration-booking-resource-reservations", "resources/{}/bookings/", "other", "resource"),
                  ("integration-booking-detail", "bookings/{}/", "foreign_booking", "booking"))
DOWNLOAD = "data-export-download"


def operation(name):
    return next(op for op in operations() if op.bare_name == name and op.method == "GET")


def wanted(name, selector):
    ident = case_id(operation(name), selector)
    return ident, qualifying(lane="a") or ident in pinned(SIGNED)


def booking_params():
    found = [(ident, route) for route in BOOKING_ROUTES for ident, keep in [wanted(route[0], "pk")] if keep]
    return [pytest.param(route, id=ident, marks=pytest.mark.inv_bookings) for ident, route in found]


def download_params():
    found = [(ident, selector) for selector in ("job_id", "token") for ident, keep in [wanted(DOWNLOAD, selector)] if keep]
    return [pytest.param(selector, id=ident, marks=pytest.mark.inv_data_export) for ident, selector in found]


@pytest.mark.parametrize("route", booking_params())
def test_booking_integration_read_conceals_a_foreign_and_missing_id(route, read_world):
    name, template, foreign_attr, kind = route
    local_obj = read_world.resource if kind == "resource" else read_world.booking
    local = signed(read_world.client, PREFIX + template.format(local_obj.pk))
    assert local.status_code == 200, (name, local.status_code, local.content[:200])
    foreign = signed(read_world.client, PREFIX + template.format(getattr(read_world, foreign_attr).pk))
    missing = signed(read_world.client, PREFIX + template.format(MISSING))
    assert foreign.status_code == missing.status_code == 404, (name, foreign.status_code, missing.status_code)
    assert foreign.content == missing.content, (foreign.content, missing.content)


@pytest.fixture
def export_world(monkeypatch):
    from types import SimpleNamespace
    from apps.data_export import services, storage
    from apps.data_export.models import DataExportJob
    from apps.makerspaces.models import MakerspaceMembership
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.return_helpers import make_space, make_user
    monkeypatch.setattr(storage, "open_archive", lambda key: io.BytesIO(b"PK d07 lane A archive"))
    rows = {}
    for tag in ("home", "away"):
        space, actor = make_space("d07a-exp-" + tag + "-" + uuid4().hex[:6]), make_user("d07a-exp-" + tag + uuid4().hex[:6])
        with boundary_tenant_write(space.pk):
            # The link is checked again when it is used: its issuer must still run the whole space.
            MakerspaceMembership.objects.create(makerspace=space, user=actor, role=MakerspaceMembership.Role.SPACE_MANAGER,
                                                assigned_role=space.roles.get(slug="space_manager"),
                                                track=MakerspaceMembership.Track.STAFF)
            job = services.create_export_job(actor, space)
            DataExportJob.objects.filter(pk=job.pk).update(status=DataExportJob.Status.AVAILABLE)  # the finished export (as the sweep census)
            job = DataExportJob.objects.get(pk=job.pk)
        rows[tag] = SimpleNamespace(space=space, actor=actor, job=job)

    def mint(tag):
        with boundary_tenant_write(rows[tag].space.pk):
            return services.issue_download_token(rows[tag].job, rows[tag].actor)[0]

    return SimpleNamespace(rows=rows, mint=mint)


@pytest.mark.parametrize("selector", download_params())
def test_export_download_refuses_a_foreign_missing_or_unknown_value(selector, export_world):
    from django.urls import reverse
    from rest_framework.test import APIClient
    from apps.data_export.models import DataExportJob
    home, away = export_world.rows["home"], export_world.rows["away"]

    def get(job_id, token):
        return APIClient().get(reverse("data-export-download", kwargs={"job_id": job_id, "token": token}))

    token = export_world.mint("home")
    assert get(home.job.pk, token).status_code == 200  # the unmodified home link downloads (and consumes the token)
    token = export_world.mint("home")
    export_world.mint("away")
    before = list(DataExportJob.objects.order_by("pk").values())
    if selector == "job_id":
        responses = [get(away.job.pk, token), get(UUID(int=MISSING), token)]
    else:
        responses = [get(home.job.pk, "d07-unknown-token"), get(home.job.pk, "d07-another-token")]
    assert [r.status_code for r in responses] == [404, 404], [(r.status_code, getattr(r, "data", None)) for r in responses]
    assert responses[0].data == responses[1].data and isinstance(responses[0].data, dict) and responses[0].data.get("detail")
    assert list(DataExportJob.objects.order_by("pk").values()) == before  # nothing consumed, nothing written
