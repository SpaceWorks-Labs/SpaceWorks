"""Decision 1132 (b) and (c): hosting switched off, and a plan edited below current usage."""
import pytest
from django.core.cache import cache

from apps.audit.models import AuditLog
from apps.managed_hosting import plans
from apps.managed_hosting.hosting_type import HOSTED, set_type
from apps.managed_hosting.models import HostingPlan
from apps.makerspaces.module_install import ModuleInstallError, install_module, uninstall_module
from apps.space_controls.models import SpaceControlState
from apps.space_controls.services_access import set_read_only

from .helpers import api, member, space, superadmin

pytestmark = pytest.mark.django_db
PLATFORM = "/api/v1/admin/platform"
Source = SpaceControlState.ReadOnlySource


@pytest.fixture
def plain(settings):
    settings.PLATFORM_DOMAIN_SUFFIX = ""
    settings.MANAGED_PLANS_ENABLED = None
    cache.clear()
    return settings


def _state(lab):
    return SpaceControlState.objects.get(makerspace=lab)


def test_switching_hosting_off_lifts_trial_and_overdue_read_only_but_not_a_manual_one(plain):
    root = superadmin()
    assert api(root).put(PLATFORM + "/hosting-switch", {"enabled": True}, format="json").status_code == 200
    trial, overdue, manual = space("trial-lab"), space("overdue-lab"), space("manual-lab")
    for lab in (trial, overdue, manual):
        set_type(root, lab, HOSTED)
    set_read_only(None, trial.pk, "Trial ended.", source=Source.TRIAL_EXPIRED)
    set_read_only(None, overdue.pk, "Invoice overdue.", source=Source.PAYMENT_OVERDUE)
    set_read_only(root, manual.pk, "Paused by the operator for review.")
    assert api(root).put(PLATFORM + "/hosting-switch", {"enabled": False}, format="json").status_code == 200
    assert _state(trial).read_only_at is None and _state(overdue).read_only_at is None
    assert _state(manual).read_only_at is not None and _state(manual).read_only_source == "manual"
    assert AuditLog.objects.filter(action="space_control.read_only_lifted").count() == 2


def test_switching_hosting_on_or_leaving_it_on_lifts_nothing(plain):
    root = superadmin()
    lab = space()
    set_read_only(None, lab.pk, "Trial ended.", source=Source.TRIAL_EXPIRED)
    api(root).put(PLATFORM + "/hosting-switch", {"enabled": True}, format="json")
    assert _state(lab).read_only_at is not None


@pytest.fixture
def hosted(managed):
    managed.MANAGED_PLANS_ENABLED = True
    lab = space("plan-lab", enabled_modules=["events", "shop"])
    plan = HostingPlan.objects.create(key="roomy", name="Roomy", limits={"members": 5})
    root = superadmin()
    plans.assign(root, lab.pk, plan.pk, trial_days=0)
    return type("W", (), dict(lab=lab, plan=plan, root=root))


def test_a_downgrade_below_usage_succeeds_and_lists_the_spaces_over_the_new_limit(hosted):
    member(hosted.lab)
    member(hosted.lab, "second-member")
    response = api(hosted.root).patch(f"{PLATFORM}/hosting-plans/{hosted.plan.pk}",
                                      {"limits": {"members": 1}, "allowed_modules": ["events"]}, format="json")
    assert response.status_code == 200, response.content
    summary = response.json()["over_limit"]
    assert [row["makerspace_id"] for row in summary] == [hosted.lab.pk]
    assert any(r["key"] == "members" and r["used"] > r["limit"] for r in summary[0]["resources"])
    assert "shop" in summary[0]["disallowed_modules"]
    hosted.lab.refresh_from_db()
    assert "shop" in hosted.lab.enabled_modules  # nothing existing is switched off


def test_new_writes_over_the_new_limit_and_new_modules_are_still_refused(hosted):
    member(hosted.lab)
    api(hosted.root).patch(f"{PLATFORM}/hosting-plans/{hosted.plan.pk}",
                           {"limits": {"members": 1}, "allowed_modules": ["events"]}, format="json")
    uninstall_module(hosted.lab, "shop")
    with pytest.raises(ModuleInstallError):
        install_module(hosted.lab, "shop")
    from apps.makerspaces import limits
    assert limits.resource_limit(hosted.lab, "members") == 1


def test_a_plan_edit_that_leaves_everyone_inside_the_limits_reports_nothing_over(hosted):
    response = api(hosted.root).patch(f"{PLATFORM}/hosting-plans/{hosted.plan.pk}", {"limits": {"members": 50}},
                                      format="json")
    assert response.status_code == 200 and response.json()["over_limit"] == []


def test_a_rename_does_not_run_the_over_limit_scan(hosted):
    response = api(hosted.root).patch(f"{PLATFORM}/hosting-plans/{hosted.plan.pk}", {"name": "Roomier"}, format="json")
    assert response.status_code == 200 and response.json()["over_limit"] == []


def test_a_dry_run_returns_the_same_summary_as_the_real_save_and_writes_nothing(hosted):
    member(hosted.lab)
    member(hosted.lab, "second-member")
    url = f"{PLATFORM}/hosting-plans/{hosted.plan.pk}"
    body = {"limits": {"members": 1}, "allowed_modules": ["events"]}
    audits = AuditLog.objects.count()
    preview = api(hosted.root).patch(url + "?dry_run=true", body, format="json")
    assert preview.status_code == 200 and preview.json()["dry_run"] is True
    hosted.plan.refresh_from_db()
    assert hosted.plan.limits == {"members": 5} and hosted.plan.allowed_modules != ["events"]
    assert AuditLog.objects.count() == audits  # no plan_updated row survives the rollback
    real = api(hosted.root).patch(url, body, format="json")
    assert real.status_code == 200 and real.json()["dry_run"] is False
    assert real.json()["over_limit"] == preview.json()["over_limit"] != []
    hosted.plan.refresh_from_db()
    assert hosted.plan.limits == {"members": 1}


def test_a_dry_run_keeps_the_same_auth_and_validation(hosted):
    url = f"{PLATFORM}/hosting-plans/{hosted.plan.pk}?dry_run=true"
    # decisions 1133/1145: exact status. A member holds no platform standing; the route's gate answers 403, preview or not.
    assert api(member(hosted.lab, "dry-member")).patch(url, {"limits": {"members": 1}}, format="json").status_code == 403
    assert api(hosted.root).patch(url, {"limits": {"nonsense": 1}}, format="json").status_code == 400
    hosted.plan.refresh_from_db()
    assert hosted.plan.limits == {"members": 5}
