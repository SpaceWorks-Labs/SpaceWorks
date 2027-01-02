"""Decisions 2458 and 2462 on the staff side: the space export and a walk-in's export state what other people were paid,
so only a browser session gets the file. A personal access token, an OAuth app connection, an API client and the staff
member's own phone are refused with a code an app can act on. Asking for an export and its status stay open."""
import csv
import io
import zipfile
from decimal import Decimal
from uuid import uuid4

import pytest
from rest_framework.test import APIClient, APIRequestFactory, force_authenticate

from apps.accounts.models import User
from apps.accounts.services_device_tokens import issue_device_token_pair
from apps.admin_api.views_member_privacy_requests import MemberDataExportDownloadView
from apps.apiclients.models import ApiClient
from apps.data_export import services, storage
from apps.data_export.models import DataExportJob
from apps.data_export.subject_services import run_subject_export
from apps.data_export.views import DataExportDownloadUrlView
from apps.payments.event_payouts.obligation_models import EventPayoutObligation
from tests.accounts.account_factories import device_grant, make_membership
from tests.api_r2 import test_person_credentials as tokens
from tests.events.ticketing_helpers import open_event
from tests.hackmoney_local.prize_helpers import pay, winning_award
from tests.hardware_requests import test_phase2_person_credential_boundary as credentials
from tests.l21b_local.test_money_and_switches import world  # noqa: F401
from tests.payments.test_event_linked_finance_item08 import _space
from tests.return_helpers import make_member
from tests.stage4.helpers import bearer_client

pytestmark = pytest.mark.django_db(transaction=True)
REFUSED = (403, "full_session_required")
AMOUNT = 471100
PAYOUTS = "events/programme/HackathonPrizePayout.csv\n"


def pair(response):
    return response.status_code, response.data.get("code")


@pytest.fixture
def files(monkeypatch):
    """What the workers put into object storage."""
    kept = {}

    def upload(key, path, *_rest):
        with zipfile.ZipFile(path) as archive:
            kept[key] = "\n".join(
                name + "\n" + archive.read(name).decode("utf-8", "replace") for name in archive.namelist())
    monkeypatch.setattr(storage, "upload_archive", upload)
    monkeypatch.setattr(storage, "signed_archive_url", lambda *_args, **_kwargs: "https://files.example.test/one.zip")
    monkeypatch.setattr("apps.data_export.views.run_data_export_task.delay", lambda *_: None)
    monkeypatch.setattr("apps.data_export.subject_views.run_subject_export_task.delay", lambda *_: None)
    return kept


def paid(space, person):
    event = open_event(space)
    EventPayoutObligation.objects.create(
        makerspace=space, event=event, event_id_snapshot=event.pk, event_title_snapshot=event.title,
        owner_member=person, source_uuid=uuid4(), source_decision_revision=1, currency="INR", approved_minor=AMOUNT)


def staff_token(kind, manager, space, monkeypatch):
    """A token made in a session with two-step sign-in, so the export's own staff check lets it through."""
    for module in (tokens, credentials):
        monkeypatch.setattr(module, "authenticated_client", lambda person: bearer_client(person, recent=True))
    return tokens._bearer(credentials.delegated_credential(kind, manager, space))


def own_phone(manager, space):
    token = issue_device_token_pair(manager, device_grant(manager, staff_makerspace_id=space.pk))[0]
    phone = APIClient()
    phone.credentials(HTTP_AUTHORIZATION=f"Bearer {token}", HTTP_X_MAKERSPACE_ID=str(space.pk))
    return phone


def only_the_browser_gets_it(token, manager, space, url, job, status_url):
    phone = own_phone(manager, space)
    for client in (token, phone):
        for target in (job.pk, uuid4()):  # asked before the file is looked up
            answer = client.post(url.format(target), {}, format="json")
            assert pair(answer) == REFUSED, answer.data
        assert client.get(status_url).status_code == 200
    assert bearer_client(manager).post(url.format(job.pk), {}, format="json").status_code == 200


def finished(job):
    job.refresh_from_db()
    assert job.status == "available", (job.failure_code, job.manifest)
    return job


@pytest.fixture
def no_api_client(settings):
    settings.API_CLIENT_AUTH_REQUIRED = False
    settings.HMAC_PROTECTED_PATH_PREFIXES = ["/api/v1/public/"]


@pytest.mark.parametrize("kind", ["pat", "oauth"])
def test_only_the_browser_gets_a_walk_ins_export(kind, files, no_api_client, monkeypatch):
    space = _space(f"token-export-{kind}", modules=("events", "membership", "member_accounts"))
    manager = make_member(f"token-export-{kind}-sm", space)
    walk_in = User.objects.create_user(username=f"token-export-{kind}-walk-in", is_walk_in=True)
    make_membership(walk_in, space)
    paid(space, walk_in)
    token = staff_token(kind, manager, space, monkeypatch)
    url = f"/api/v1/admin/makerspaces/{space.pk}/members/{walk_in.pk}/data-export"
    assert token.post(url, {"reason": "Asked at the desk"}, format="json").status_code == 202
    job = DataExportJob.objects.get(makerspace=space)
    run_subject_export(job.pk)
    assert str(AMOUNT) in files[finished(job).object_key]  # the file does state what was paid
    only_the_browser_gets_it(token, manager, space, url + "/{}/download", job, url)


@pytest.mark.parametrize("kind", ["pat", "oauth"])
def test_only_the_browser_gets_the_space_export(kind, files, no_api_client, world, monkeypatch):  # noqa: F811
    award, members = winning_award(world, amount=Decimal("4711.00"), second_member=False)
    pay(world, award)
    space, manager = world.space, world.manager
    token = staff_token(kind, manager, space, monkeypatch)
    url = f"/api/v1/admin/makerspace/{space.pk}/data-exports"
    made = token.post(url, {}, format="json")
    assert made.status_code == 201, made.data
    job = DataExportJob.objects.get(makerspace=space)
    services.run_export_job(job.pk)
    text = files[finished(job).object_key]
    rows = csv.DictReader(io.StringIO(text[text.index(PAYOUTS) + len(PAYOUTS):]))
    row = next(rows)  # the file names who was paid, and how much
    assert (row["recipient_id"], Decimal(row["amount"])) == (str(members[0]), Decimal("4711"))
    only_the_browser_gets_it(token, manager, space, url + "/{}/download-url", job, f"{url}/{job.pk}")


@pytest.mark.parametrize("view,extra", [(DataExportDownloadUrlView, {}), (MemberDataExportDownloadView, {"user_id": 1})])
def test_an_api_client_never_gets_the_file(view, extra):
    space = _space("client-export", modules=("events", "membership"))
    request = APIRequestFactory().post("/", {}, format="json")
    request.api_client = ApiClient(client_id="client-export", label="Client export")
    force_authenticate(request, user=make_member("client-export-sm", space))
    assert pair(view.as_view()(request, makerspace_id=space.pk, job_id=uuid4(), **extra)) == REFUSED
