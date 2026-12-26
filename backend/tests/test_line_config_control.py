from datetime import timedelta

import pytest
from django.contrib import admin
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.db import ProgrammingError
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.boxes.models import QrCode
from apps.hosting_requests.models import HostingRequest
from apps.integrations.models_contract import NotificationEnvelope
from apps.space_controls.models import SpaceControlState
from config.control_attention import attention_items
from tests.accounts.ua1_helpers import merged_shell
from tests.control_restructure_local.test_control_catalog import control
from tests.return_helpers import make_product, make_space, make_user
from tests.tenant_migration.source_gate_helpers import close_gate, make_actor

pytestmark = pytest.mark.django_db


@pytest.fixture
def qr_pages(monkeypatch):
    model_admin = admin.site._registry[QrCode]
    monkeypatch.setattr(model_admin, "list_per_page", 1)
    monkeypatch.setattr(model_admin, "ordering", ("pk",))
    rows = []
    for slug in ("open-qr-page", "second-qr-page"):
        space = make_space(slug)
        product = make_product(space, name=slug)
        rows.append(QrCode.objects.create(
            makerspace=space, target_type=QrCode.TargetType.PRODUCT, target_id=product.pk,
        ))
    return rows


def select_all(row=None):
    data = {"action": ["revoke_selected", ""], "index": "0", "select_across": "1"}
    if row is not None:
        data[ACTION_CHECKBOX_NAME] = str(row.pk)
    return data


@pytest.mark.parametrize("tick_first_page", [False, True])
def test_select_across_refuses_a_frozen_tenant_on_the_second_page(qr_pages, tick_first_page):
    first, second = qr_pages
    close_gate(second.makerspace, make_actor())
    data = select_all(first if tick_first_page else None)
    response = control().post(reverse("admin:boxes_qrcode_changelist"), {**data, "control_confirmed": "yes"})
    assert (response.status_code, response.json()["code"]) == (423, "tenant_migration_quiesced")
    assert list(QrCode.objects.filter(pk__in=[first.pk, second.pk]).values_list("status", flat=True)) == [
        QrCode.Status.ACTIVE, QrCode.Status.ACTIVE,
    ]


def test_select_across_confirmation_counts_both_pages(qr_pages):
    first, second = qr_pages
    url = reverse("admin:boxes_qrcode_changelist")
    client = control()
    response = client.post(url, select_all(first))
    assert response.status_code == 200
    assert response.template_name == "admin/control/confirm_action.html"
    assert response.context_data["row_count"] == 2
    assert [qr.pk for qr in response.context_data["rows"]] == [first.pk, second.pk]

    filtered = client.post(f"{url}?makerspace__id__exact={first.makerspace_id}", select_all(first))
    assert filtered.status_code == 200
    assert filtered.context_data["row_count"] == 1


@pytest.mark.parametrize("confirmed", [False, True])
def test_select_across_over_limit_is_refused_even_on_repost(qr_pages, monkeypatch, confirmed):
    monkeypatch.setattr("config.admin_confirm.SELECT_ACROSS_LIMIT", 1)
    data = select_all(qr_pages[0])
    if confirmed:
        data["control_confirmed"] = "yes"
    response = control().post(reverse("admin:boxes_qrcode_changelist"), data)
    assert (response.status_code, response.json()["code"]) == (400, "control_action_selection_too_large")
    assert response.json()["detail"] == "This action applies to 2 rows. Narrow the selection to 1 or fewer and try again."


@pytest.mark.parametrize("panel", ["attention", "totals"])
def test_dashboard_keeps_other_panels_when_one_query_fails(monkeypatch, panel):
    def unavailable(*args, **kwargs):
        raise ProgrammingError("query unavailable")

    if panel == "attention":
        monkeypatch.setattr(HostingRequest.objects, "filter", unavailable)
        message = b"Attention counts could not be read just now."
        other_panel = "control_space_totals"
    else:
        monkeypatch.setattr("config.control_dashboard.scope_account_rows", unavailable)
        message = b"Space and account totals could not be read just now."
        other_panel = "control_attention"
        SpaceControlState.objects.create(makerspace=make_space("paused-dashboard"), suspended_at=timezone.now(),
                                         suspension_reason="Unpaid")

    response = control().get(reverse("admin:index"))
    assert response.status_code == 200
    assert message in response.content
    assert response.context_data[other_panel]


def test_accounts_tile_matches_account_changelist_with_retired_shell():
    shell = make_user("retired-shell")
    merged_shell(shell, make_user("retired-shell-survivor"))  # a shell only comes from an account merge
    client = control()
    response = client.get(reverse("admin:index"))
    accounts = client.get(reverse("admin:accounts_user_changelist"))
    assert (response.status_code, accounts.status_code) == (200, 200)
    listing = accounts.context_data["cl"]
    assert not listing.queryset.filter(pk=shell.pk).exists()
    tile = next(row for row in response.context_data["control_space_totals"] if str(row["label"]) == "Accounts")
    assert tile["value"] == listing.result_count


def test_attention_counts_each_scheduled_space_once_and_drops_partial_outbox_link():
    now = timezone.now()
    space = make_space("scheduled-and-purged")
    SpaceControlState.objects.create(
        makerspace=space, archive_on=now + timedelta(days=1), purge_due_at=now + timedelta(days=2),
    )
    for n in range(2):
        envelope = NotificationEnvelope.objects.create(
            makerspace=space, feature="loans", event="test", audience="staff", dedup_key=f"outbox-probe-{n}",
        )
        NotificationEnvelope.objects.filter(pk=envelope.pk).update(created_at=now - timedelta(hours=2))

    items = {str(row["label"]): row for row in attention_items(now)}
    assert items["Spaces scheduled to be archived or purged"]["count"] == 1
    stuck = items["Messages stuck for more than 30 minutes"]
    assert (stuck["count"], stuck["link"]) == (2, None)
