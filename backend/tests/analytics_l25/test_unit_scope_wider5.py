"""unit-scope-wider-5 F1, F2 (decision 2297): a unit-limited manager never changes or opens whole-space analytics."""
import pytest
from django.urls import reverse

from apps.analytics.models import AnalyticsConnection
from apps.audit.models import AuditLog
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.models_member_units import MemberUnit, StaffUnitScope
from tests.makerspaces.l4_helpers import features_on

from .helpers import client_for, manager, space, space_url

pytestmark = pytest.mark.django_db(transaction=True)

WRITES = (
    ("patch", "admin-makerspace-analytics-connection"), ("post", "admin-makerspace-analytics-login"),
    ("delete", "admin-makerspace-analytics-login"), ("post", "admin-makerspace-analytics-login-rotate"),
    ("patch", "admin-makerspace-grafana-connection"), ("post", "admin-makerspace-grafana-token"),
    ("delete", "admin-makerspace-grafana-token"), ("post", "admin-makerspace-grafana-test"),
    ("patch", "admin-makerspace-telemetry"),
)


def limit(makerspace, user):
    features_on(makerspace, "units", "unit_scoped_staff")
    unit = MemberUnit.objects.create(makerspace=makerspace, code="A", name="A", slug="a", path="/A/")
    StaffUnitScope.objects.create(makerspace=makerspace, unit=unit,
                                  membership=MakerspaceMembership.staff_tracks.get(makerspace=makerspace, user=user))


def test_a_limited_manager_changes_nothing_and_the_whole_space_manager_still_does():
    makerspace = space("w5")
    limited, whole = manager(makerspace), manager(makerspace)
    limit(makerspace, limited)
    client = client_for(limited)
    for method, name in WRITES:
        url = reverse(name, args=[makerspace.pk])
        response = getattr(client, method)(url, {"confirm": True}, format="json")
        assert (response.status_code, response.data.get("code")) == (403, "unit_scope_forbids"), (method, name)
    assert not AnalyticsConnection.objects.filter(makerspace=makerspace).exists()
    assert client.get(space_url("", makerspace)).data["can_manage"] is False
    assert client.get(space_url("-connection", makerspace)).status_code == 200
    allowed = client_for(whole).patch(space_url("-connection", makerspace),
                                      {"metabase_url": "https://mb.example.org"}, format="json")
    assert allowed.status_code == 200, allowed.data


def test_a_login_made_by_a_now_limited_manager_is_named_to_whole_space_staff():
    makerspace = space("w5n")
    maker, whole = manager(makerspace, "w5n-maker"), manager(makerspace)
    row = AnalyticsConnection.objects.create(makerspace=makerspace, login_role="spaceworks_an_w5n")
    AuditLog.objects.create(actor=maker, action="analytics.login_created", makerspace=makerspace,
                            target_type="analytics.analyticsconnection", target_id=str(row.pk))
    url = space_url("-connection", makerspace)
    assert client_for(whole).get(url).data["login"]["narrow_maker"] == ""
    limit(makerspace, maker)
    assert client_for(whole).get(url).data["login"]["narrow_maker"] == "w5n-maker"
    assert client_for(maker).get(url).data["login"]["narrow_maker"] == ""
    AuditLog.objects.create(actor=whole, action="analytics.login_rotated", makerspace=makerspace,
                            target_type="analytics.analyticsconnection", target_id=str(row.pk))
    assert client_for(whole).get(url).data["login"]["narrow_maker"] == ""


OPENS = (("admin-makerspace-analytics-embed", 7), ("admin-makerspace-grafana-embed", "main"),
         ("admin-makerspace-grafana-render", "main"))


def test_a_limited_viewer_opens_no_dashboard_and_the_summary_says_why():
    makerspace = space("w5o")
    limited, whole = manager(makerspace), manager(makerspace)
    limit(makerspace, limited)
    client = client_for(limited)
    for name, key in OPENS:
        response = client.get(reverse(name, args=[makerspace.pk, key]))
        assert (response.status_code, response.data.get("code")) == (403, "unit_scope_forbids"), name
    assert not AuditLog.objects.filter(action__contains="dashboard_viewed").exists()
    assert client.get(space_url("", makerspace)).data["can_open"] is False
    assert client_for(whole).get(space_url("", makerspace)).data["can_open"] is True
