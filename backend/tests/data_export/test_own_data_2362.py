"""Decision 2362: a restricted, suspended or former member keeps the way to their own data, and to nothing else."""
from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from django.http import Http404
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.restricted_admission import OWN_DATA_ROUTES, restricted_route_admitted
from apps.data_export import subject_services, subject_views
from apps.data_export.models import DataExportJob
from apps.makerspaces import notifications_l4, own_data_access
from apps.makerspaces.handle_gate import assert_handle_chosen
from apps.makerspaces.models import MakerspaceMembership
from tests.data_export.test_subject_access import subject_setup  # noqa: F401

EXPORTS = ["member-subject-export-list", "member-subject-export-detail", "member-subject-export-download"]


@pytest.fixture
def asked(monkeypatch):
    """The membership lookup, answered here: a row that has ended. Records what was asked."""
    seen = []
    row = SimpleNamespace(status="revoked", makerspace=SimpleNamespace(pk=4))
    rows = SimpleNamespace(select_related=lambda *_: SimpleNamespace(filter=lambda **terms: seen.append(terms) or terms))
    monkeypatch.setattr(own_data_access, "MakerspaceMembership", SimpleNamespace(objects=rows))
    monkeypatch.setattr(own_data_access, "servable_queryset",
                        lambda query, relation: seen.append(relation) or SimpleNamespace(first=lambda: row))
    return SimpleNamespace(terms=seen, row=row)


@pytest.mark.parametrize("status", ["active", "restricted", "suspended"])
def test_the_own_membership_counts_whatever_its_state(asked, status):
    person = User(pk=9, access_status=status)
    assert own_data_access.own_data_membership(person, 4) is asked.row
    assert asked.terms == [{"user": person, "makerspace_id": 4}, "makerspace"]  # own rows in a space that is served


@pytest.mark.parametrize("fields", [
    {"is_active": False}, {"is_walk_in": True}, {"account_kind": "staff"}, {"account_kind": "platform"},
    {"merged_into_id": 3}, {"is_tenant_dump_stub": True}, {"access_status": "deactivated"}, {"pk": None},
])
def test_an_account_that_cannot_sign_in_as_a_person_is_not_even_looked_up(asked, fields):
    assert own_data_access.own_data_membership(User(**{"pk": 9, "access_status": "active", **fields}), 4) is None
    assert asked.terms == []


def _request(name, method="GET"):
    return SimpleNamespace(method=method, resolver_match=SimpleNamespace(url_name=name, namespace="", kwargs={}))


@pytest.mark.parametrize("status", ["restricted", "suspended"])
def test_a_limited_session_reaches_its_export_and_no_other_account_page(status):
    person = User(pk=9, access_status=status)
    assert OWN_DATA_ROUTES == {*EXPORTS, "member-erasure-requests", "member-erasure-request-withdraw"}
    assert all(restricted_route_admitted(person, _request(name)) for name in OWN_DATA_ROUTES)
    assert all(restricted_route_admitted(person, _request(name)) for name in EXPORTS)
    assert not any(restricted_route_admitted(person, _request(name)) for name in (
        "member-account-membership", "member-account-profile", "member-consents", "admin-member-data-export"))
    staff_shell = User(pk=9, access_status=status, account_kind="staff")
    assert not any(restricted_route_admitted(staff_shell, _request(name)) for name in EXPORTS)


def test_a_missing_username_does_not_hold_the_export_back(monkeypatch):
    monkeypatch.setattr("apps.makerspaces.handle_gate.needs_handle", lambda _user: True)
    for name in ("member-subject-export-list", "member-subject-export-download", "member-erasure-request-withdraw"):
        assert_handle_chosen(_request(name, "POST"), User(pk=9, access_status="active"))


def test_the_view_answers_404_to_a_stranger_and_serves_a_former_member(monkeypatch):
    switches = []
    monkeypatch.setattr(subject_views, "require_module", lambda _space, key: switches.append(key))
    monkeypatch.setattr(subject_views, "require_feature", lambda _space, key: switches.append(key))
    view, request, space = subject_views.SubjectExportBaseView(), SimpleNamespace(user=User(pk=9)), SimpleNamespace(pk=4)
    view.kwargs = {}
    monkeypatch.setattr(subject_views, "refuse_unless_operator_file", lambda *_: None)  # a paused space, decision 2365
    monkeypatch.setattr(subject_views, "own_data_membership", lambda *_: None)
    with pytest.raises(Http404):
        view.makerspace(request, 4, creating=True)
    assert switches == []
    monkeypatch.setattr(subject_views, "own_data_membership",
                        lambda *_: SimpleNamespace(status="revoked", makerspace=space))
    assert view.makerspace(request, 4, creating=True) is space
    assert switches == ["membership", "member_accounts", "membership.self_export"]  # the space's switches still count


def test_a_former_member_hears_that_their_file_is_ready(monkeypatch):
    membership = SimpleNamespace(pk=7, status="revoked", user_id=9)
    job = "0b0f7b0e-0000-4000-8000-000000000001"
    ready = SimpleNamespace(filter=lambda **_: SimpleNamespace(values_list=lambda *_, **__: [job]))
    monkeypatch.setattr(notifications_l4, "_load_membership", lambda _envelope: membership)
    monkeypatch.setattr(notifications_l4, "scoped", lambda *_, **_more: ready)
    envelope = SimpleNamespace(event="data_export_ready", recipient_id=9, makerspace_id=4,
                               revision=notifications_l4.revision(7, job))
    assert notifications_l4._data_export_eligible(envelope)
    envelope.recipient_id = 10
    assert not notifications_l4._data_export_eligible(envelope)


def test_the_worker_tells_whoever_can_open_the_file(monkeypatch):
    told, membership = [], SimpleNamespace(status="revoked")
    monkeypatch.setattr(subject_services, "own_data_membership", lambda *_: membership)
    monkeypatch.setattr(subject_services, "subject_write", lambda _: nullcontext())
    monkeypatch.setattr(notifications_l4, "notify_data_export_ready", lambda row, job: told.append((row, job)))
    subject_services._tell_subject(SimpleNamespace(pk=1, makerspace_id=4, requested_by=User(pk=9)))
    assert told == [(membership, "1")]


# --- With a database ---------------------------------------------------------------------------------------------

@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("account, membership", [("restricted", "active"), ("suspended", "active"), ("active", "revoked")])
def test_through_the_real_sign_in(subject_setup, settings, monkeypatch, account, membership):  # noqa: F811
    settings.PASSWORD_BREACH_CHECK_ENABLED = False
    member, _other, local, foreign, own = subject_setup
    monkeypatch.setattr("apps.data_export.subject_views.run_subject_export_task.delay", lambda *_: None)
    member.set_password("Own data password 2362!")
    member.save(update_fields=["password"])
    MakerspaceMembership.objects.filter(pk=own.pk).update(status=membership)
    User.objects.filter(pk=member.pk).update(access_status=account)
    client = APIClient()
    signed_in = client.post("/api/v1/auth/login", {"username": member.username, "password": "Own data password 2362!"},
                            format="json")
    assert signed_in.status_code == 200, signed_in.data
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {signed_in.data['access']}")
    exports = reverse("member-subject-export-list", args=[local.pk])
    assert client.get(exports).data["count"] == 0
    assert client.post(exports, {}, format="json").status_code == 202
    assert client.get(exports).data["count"] == 1
    assert DataExportJob.objects.get().requested_by_id == member.pk
    MakerspaceMembership.objects.filter(user=member, makerspace=foreign).delete()
    assert client.get(reverse("member-subject-export-list", args=[foreign.pk])).status_code == 404


@pytest.mark.django_db
@pytest.mark.parametrize("off", ["membership", "member_accounts", "membership.self_export"])
def test_a_switched_off_export_is_named_to_its_owner_and_hidden_from_everybody_else(subject_setup, off):  # noqa: F811
    member, other, local, foreign, _own = subject_setup
    MakerspaceMembership.objects.filter(user=other, makerspace=foreign).delete()
    foreign.enabled_modules = [key for key in foreign.enabled_modules if key != off]
    foreign.enabled_features = [key for key in foreign.enabled_features if key != off]
    foreign.save(update_fields=["enabled_modules", "enabled_features"])
    client = APIClient()
    for person, code in ((member, "feature_disabled" if "." in off else "module_disabled"), (other, "not_found")):
        client.force_authenticate(person)
        for name in EXPORTS:
            args = [foreign.pk] if name.endswith("list") else [foreign.pk, "00000000-0000-4000-8000-000000000001"]
            answer = (client.post if name.endswith("download") else client.get)(reverse(name, args=args))
            assert (answer.status_code, answer.data["code"]) == (404, code), (name, person.username)
