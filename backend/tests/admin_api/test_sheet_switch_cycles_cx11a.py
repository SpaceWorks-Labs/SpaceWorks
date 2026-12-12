"""Sheet switches gate the actual import parser; only external DNS/HTTP is simulated."""
import pytest

from tests.admin_api.test_sheet_import_views import URL, google
from tests.modules.switch_gap_helpers_cx11a import http_cycle
from tests.modules.test_switch_matrix_objects_ev_world import world

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("programme", [False, True])
def test_sheet_switch_off_fetches_nothing_and_restores_same_import_target(google, native, programme):
    space, client, _, rows = world(native)
    key = "membership.id_programmes_import_sheets" if programme else "membership.import_sheets"
    name = "admin-id-programme-import-preview" if programme else "admin-member-import-preview"
    kwargs = {"pk": rows["programme"].pk} if programme else {"makerspace_id": space.pk}
    if programme:
        google["body"] = b"Full Name,Email\r\nRetained Import,new-import@example.test\r\n"
    def on(response):
        assert response.data["source"] == "google_sheet"
        assert len(response.data["sheet_sha256"]) == 64
    def off(response):
        assert google["calls"] == 1
        assert response.data["feature"] == key
    http_cycle(space, client, key, name, kwargs, method="post", body={"source": "google_sheet", "url": URL},
        request_format="json" if programme else "multipart", inspect=on, inspect_off=off)
    assert google["calls"] == 2
