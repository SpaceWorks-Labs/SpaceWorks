"""GAP-MEMBER3 tenancy sweep for the member routes that carry ``<makerspace_id>`` (decisions 1150, 1168).

Invariant, asserted per route with exact statuses: a signed-in member of ANOTHER space who addresses this space is refused
BEFORE the body is read, with the same status as for a space id that does not exist, and the exact (status, code) is
pinned in ``gmem3_tenancy_pins.json``. The wording of the refusal may differ (a space id is not secret, decision 1168);
what must never differ is the status, because a 400 for the real space and a 404 for the unknown one means the route
validated the body before authorizing (decision 1169). The three applicant upload routes (``member-admission-file-presign``,
``-file-complete`` and ``-photo``) are NOT in this sweep: an applicant needs no membership of the space they apply to
(decisions 486/494), so a stranger legitimately reaches their body check; GAP-MEMBER3B proves their authorize-first order,
module-off 404 and foreign-id == missing in ``tests/makerspaces/test_flow_member_admission_uploads_gm3x.py``.
"""
import json
import re
import uuid
from pathlib import Path

import pytest
from django.urls import Resolver404, resolve

from tests.flows import route_enum
from tests.r2_superadmin_local.helpers import api, member, space

pytestmark = pytest.mark.django_db
HERE = Path(__file__).parent
KEYS = [tuple(k) for k in json.loads((HERE / "gmem3_tenancy_keys.json").read_text(encoding="utf-8"))]
_PINS_FILE = HERE / "gmem3_tenancy_pins.json"
PINS = json.loads(_PINS_FILE.read_text(encoding="utf-8")) if _PINS_FILE.is_file() else None
ZERO_UUID = "00000000-0000-0000-0000-000000000001"


def _path_for(route, space_pk):
    base = route_enum.normalise(route)
    for fill in ("1", ZERO_UUID, "x", "a" * 32, "a" * 43):
        path = re.sub(r"<makerspace_id>", str(space_pk), base)
        path = re.sub(r"<\w+>", fill, path).split("?")[0]
        try:
            resolve(path)
            return path
        except Resolver404:
            continue
    return None


def _verb(key):
    return key[1] if key[1] != "*" else "POST"


def _observe(response):
    data = getattr(response, "data", None)
    code = data.get("code") if isinstance(data, dict) and response.status_code >= 400 else None
    return [response.status_code, code]


_PARAMS = KEYS


@pytest.mark.parametrize("key", _PARAMS, ids=lambda k: f"{k[0]}-{k[1]}")
def test_a_member_of_another_space_gets_exactly_what_an_unknown_space_gets(key):
    routes = route_enum.http_routes()
    route = routes[key]["route"]
    mine, theirs = space("gmem3-ten-a"), space("gmem3-ten-b")
    outsider = api(member(theirs, "gmem3-ten-outsider"))
    unknown = uuid.uuid4() if isinstance(mine.pk, uuid.UUID) else 10**9
    real_path, ghost_path = _path_for(route, mine.pk), _path_for(route, unknown)
    assert real_path and ghost_path, f"cannot build a URL for {key}"
    real = outsider.generic(_verb(key), real_path, "{}", content_type="application/json")
    ghost = outsider.generic(_verb(key), ghost_path, "{}", content_type="application/json")
    assert real.status_code == ghost.status_code, (key, real.status_code, ghost.status_code)
    observed = _observe(real)
    if PINS is None:
        print("GMEM3OBS:" + json.dumps([f"{key[0]}|{key[1]}", observed]))
        return
    assert observed == PINS[f"{key[0]}|{key[1]}"], (key, observed)
    assert real.status_code >= 400 and real.status_code < 500, (key, observed, "a stranger must be refused")
