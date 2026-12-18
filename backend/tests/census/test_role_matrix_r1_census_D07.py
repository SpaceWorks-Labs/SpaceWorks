"""R1 setup, construction and independent exact policy/transport regressions."""
from types import SimpleNamespace

import pytest
from django.http import HttpResponse
from drf_spectacular.utils import extend_schema
from rest_framework import generics, serializers

from tests.census.adapters.serializer_factory_D06 import World
from tests.census.assertions_census_D07 import ControlRefused, require_success, success_contract
from tests.census.test_objects_census_D07 import object_world
from tests.census.test_roles_census_D07 import role_world

pytestmark = [pytest.mark.django_db, pytest.mark.area_auth, pytest.mark.area_tenancy]


def test_role_fixture_provisions_the_real_global_fence_before_creating_people(role_world):
    from apps.encryption.models import PiiGlobalWriteFence
    from apps.encryption.write_fence import assert_mapped_write_allowed
    assert PiiGlobalWriteFence.objects.filter(pk=1).count() == 1
    assert_mapped_write_allowed(None)
    assert {actor.username for actor in role_world.actors.values()} == {
        "d07-" + slug for slug in role_world.actors}


def test_model_sampler_binds_context_aware_unique_slug_validators_and_keeps_uniqueness(object_world):
    from apps.organizations.models import Organization
    from tests.census.adapters.d07_models import field_value
    from tests.census.adapters.d07_factory import from_objects
    world = from_objects(object_world.home, object_world.actor, object_world.rows[object_world.home.pk],
                         object_world.clients)
    field = Organization._meta.get_field("slug")
    first = field_value(Organization, field, world, frozenset())
    Organization.objects.create(name="First census organization", slug=first)
    second = field_value(Organization, field, world, frozenset())
    assert first != second
    for value in (first, second):
        field.run_validators(value)
        assert value.startswith("d07-")


def test_map_url_uses_the_maps_grammar_and_all_original_validators():
    from apps.makerspaces.models import Makerspace
    from rest_framework.serializers import ModelSerializer
    from tests.census.adapters.d07_inputs import sample
    field = Makerspace._meta.get_field("map_url")
    kind, options = ModelSerializer().build_standard_field("map_url", field)
    sample_field = kind(**options)
    assert sample(sample_field, World(), "map_url") == "https://www.google.com/maps"
    assert sample_field.run_validation("https://www.google.com/maps") == "https://www.google.com/maps"
    with pytest.raises(serializers.ValidationError) as failure:
        sample_field.run_validation("https://example.com")
    assert failure.value.get_codes() == ["invalid"]


def test_programme_companions_are_shared_and_the_revision_names_the_actual_stage_form(object_world):
    from django.apps import apps
    from tests.census.adapters.d07_models import local_row
    from tests.census.adapters.d07_factory import from_objects
    world = from_objects(object_world.home, object_world.actor, object_world.rows[object_world.home.pk],
                         object_world.clients)
    stage = local_row(apps.get_model("events.EventStageForm"), world)
    revision = local_row(apps.get_model("events.EventFormRevision"), world)
    team = local_row(apps.get_model("events.HackathonTeam"), world)
    assert (stage.current_revision_id, revision.selector_id, revision.selector_kind) == (revision.pk, stage.pk, "stage")
    assert revision.schema["form_id"] == str(stage.form_id)
    assert list(team.memberships.values_list("member_id", "state")) == [(world.actor.pk, "active")]
    assert team.event_id == stage.event_id == revision.event_id == world.objects["event"].pk


def test_submission_fixture_is_a_real_save_submit_with_snapshot_and_command_receipts(object_world):
    from apps.audit.models import AuditLog
    from apps.events.models import EventCommandReceipt
    from apps.events.submissions.models_projects import HackathonSubmission, SubmissionSnapshot
    from apps.events.submissions.workflow import canonical_digest
    from apps.events.submissions.pii import prepare_documents
    from tests.census.adapters.d07_models import local_row
    from tests.census.adapters.d07_factory import from_objects
    world = from_objects(object_world.home, object_world.actor, object_world.rows[object_world.home.pk],
                         object_world.clients)
    from tests.census.adapters.d07_workflow_rows import programme_rows
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    with boundary_tenant_write(world.space.pk):
        programme_rows(world)
    before = set(EventCommandReceipt.objects.filter(event=world.objects["event"], actor=world.actor)
                 .values_list("pk", flat=True))
    snapshot = local_row(SubmissionSnapshot, world)
    project = local_row(HackathonSubmission, world)
    with prepare_documents(project.event_id):
        assert snapshot.project["title"] == "Census project"
        assert snapshot.content_sha256 == canonical_digest({"project": snapshot.project, "members": [world.actor.pk]})
    assert (project.state, project.current_snapshot_id, snapshot.submission_id) == ("submitted", snapshot.pk, project.pk)
    receipts = EventCommandReceipt.objects.filter(event_id=project.event_id, actor=world.actor).exclude(pk__in=before)
    # Stage-plan replacement, save and submit each persist exactly one receipt.
    assert receipts.count() == 3
    assert sorted(row.response_reference["snapshot_id"] for row in receipts
                  if row.response_reference.get("snapshot_id")) == [snapshot.pk]
    assert list(AuditLog.objects.filter(target_id=str(project.pk), action__in=[
        "event.submission_save", "event.submission_submit"]).order_by("pk").values_list("action", flat=True)) == [
        "event.submission_save", "event.submission_submit"]


def test_api_client_fixture_uses_real_issuance_and_retains_a_decryptable_tenant_bound_secret(object_world):
    from apps.apiclients.models import ApiClient
    from apps.apiclients.scope_registry import PUBLIC_READ
    from tests.census.adapters.d07_models import local_row
    from tests.census.adapters.d07_factory import from_objects
    world = from_objects(object_world.home, object_world.actor, object_world.rows[object_world.home.pk],
                         object_world.clients)
    client = local_row(ApiClient, world)
    assert (client.makerspace_id, client.created_by_id, client.scopes, client.allowed_origins) == (
        world.space.pk, world.actor.pk, [PUBLIC_READ], ["https://example.com"])
    assert len(client.get_secret()) == 43
    assert local_row(ApiClient, world).pk == client.pk


class Item(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)


class ImplicitList(generics.ListCreateAPIView):
    serializer_class = Item


class DeclaredDelete(generics.DestroyAPIView):
    @extend_schema(request=None, responses={204: None})
    def delete(self, request):
        raise AssertionError("Only schema inspection is allowed")


def test_implicit_drf_success_is_declared_by_mixin_and_pagination_never_observed_http():
    callback = ImplicitList.as_view()
    get = SimpleNamespace(callback=callback, method="GET", path="/census/implicit", key="implicit-get", bare_name="implicit-get")
    post = SimpleNamespace(callback=callback, method="POST", path="/census/implicit", key="implicit-post", bare_name="implicit-post")
    assert success_contract(get) == (200, None, ("__nonempty_page__",))
    assert success_contract(post) == (201, None, ("id",))


def test_no_content_control_requires_both_exact_204_and_an_actually_empty_body():
    op = SimpleNamespace(callback=DeclaredDelete.as_view(), method="DELETE", path="/census/delete", key="delete", bare_name="delete")
    assert success_contract(op) == (204, None, ("__no_content__",))
    response = HttpResponse(status=204)
    assert require_success(op, response) is response
    with pytest.raises(ControlRefused):
        require_success(op, HttpResponse("unexpected", status=204))
    with pytest.raises(ControlRefused):
        require_success(op, HttpResponse(status=200))


def test_a_scoped_list_without_a_base_action_cannot_turn_missing_permission_into_empty_success():
    from tests.census.adapters.d07_authority import ALL, FILTER, REFUSED, FILTERED, verdict
    from tests.census.test_role_matrix_census_D07 import expectation
    lone_scope = {(FILTER, frozenset({"view_inventory"}))}
    assert verdict(lone_scope, "event_manager", {"manage_events"}) == REFUSED
    area_list = {(ALL, frozenset({"view_audit"})), (FILTER, frozenset({"manage_machines"}))}
    assert verdict(area_list, "inventory_manager", {"view_audit"}) == FILTERED
    assert verdict(area_list, "event_manager", {"manage_events"}) == REFUSED
    assert expectation(FILTERED, (200, None, ("__nonempty_page__",))) == ((200, None), {
        "count": 0, "results": [], "next": None, "previous": None})
    assert expectation(REFUSED, (200, None, ("__nonempty_page__",))) == ((403, "permission_denied"), None)


def test_native_control_has_its_own_current_server_owned_recent_proof(object_world):
    from rest_framework_simplejwt.tokens import AccessToken
    from apps.accounts.models_reauthentication import ReauthenticationSession
    from apps.accounts.reauthentication import versions, WINDOW
    from django.utils import timezone
    raw = object_world.clients["native"]._credentials["HTTP_AUTHORIZATION"].removeprefix("Bearer ")
    token = AccessToken(raw)
    row = ReauthenticationSession.objects.get(session_id="device:" + token["device_family_id"],
        user=object_world.actor, surface="member", **versions(object_world.actor))
    assert timezone.now() - WINDOW <= row.auth_time <= timezone.now()
    assert row.session_id != token.get("sid")


def test_every_fixed_d07_8_operation_has_an_independent_policy_and_no_xfail():
    from importlib import import_module
    from tests.census.adapters.d07_authority import REVIEWED_POLICY
    from tests.census.local_refusals_census_D07 import D07_8
    from tests.census.test_role_matrix_census_D07 import role_case
    assert len(D07_8) == 47
    assert set(D07_8) <= REVIEWED_POLICY.keys()
    for (callback, method), source in D07_8.items():
        module, _, cls = callback.rpartition(".")
        case = role_case(SimpleNamespace(cls=getattr(import_module(module), cls), method=method, path="/census/pin"))
        assert not case.marks  # role_case passes a list of marks (empty here); `== ()` only held for a tuple
        assert source.startswith("apps/") and ":" in source


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_machine_session_list_requires_base_action_and_returns_exact_empty_page_outside_type_scope(object_world, transport):
    from apps.machines.models import MachineType
    from tests.census.inventory_census_D07 import clients_for, operations, answer, send
    from tests.census.test_role_matrix_census_D07 import refused_request
    from tests.fixed_roles.helpers import staff_account
    from apps.admin_api.views_machine_sessions import MachineSessionListView
    space = object_world.home
    unrelated = MachineType.objects.create(makerspace=space, name="Unrelated type", slug="d07-r1-unrelated")
    scoped = staff_account(space, "d07-r1-type-manager", "machine_manager", machine_types=[unrelated])
    no_action = staff_account(space, "d07-r1-no-base-action", "event_manager")
    op = next(op for op in operations() if op.cls is MachineSessionListView and op.method == "GET")
    bindings = {"makerspace_id": space.pk}
    control = send(object_world.clients[transport], op, bindings=bindings)
    assert answer(control) == (200, None)
    assert control.data["count"] == 1
    assert [row["id"] for row in control.data["results"]] == [object_world.rows[space.pk]["machines.MachineSession"].pk]
    # Same tenant, real action, real links to another type: this is an area
    # narrowing witness, not an empty table or a role lacking the base action.
    command = SimpleNamespace(operation=op, body=None, bindings=bindings)
    filtered = refused_request(clients_for(scoped, space)[transport], command)
    assert answer(filtered) == (200, None)
    assert filtered.data == {"count": 0, "results": [], "next": None, "previous": None}
    refused = refused_request(clients_for(no_action, space)[transport], command)
    assert answer(refused) == (403, "permission_denied")


def test_d07_8_lookup_visibility_does_not_grant_an_action_or_widen_member_scope(role_world):
    from apps.accounts import rbac
    from apps.admin_api.permissions import require_action
    from apps.makerspaces.models import Makerspace
    from rest_framework.exceptions import PermissionDenied
    from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes
    staff = role_world.actors["event_manager"]
    member = role_world.actors["member"]
    action, rows = rbac.Action.VIEW_INVENTORY, Makerspace.objects.all()
    before = domain_audit_count()
    with no_domain_writes(route_name="d07-8-lookup"):
        assert list(rbac.scope_by_action(staff, action, rows, field="pk")) == []
        assert list(rbac.scope_by_action_or_local_staff(staff, action, rows, field="pk")
                    .values_list("pk", flat=True)) == [role_world.home.pk]
        assert list(rbac.scope_by_action_or_local_staff(member, action, rows, field="pk")) == []
        with pytest.raises(PermissionDenied) as denied:
            require_action(staff, action, role_world.home.pk)
        assert (denied.value.status_code, denied.value.get_codes()) == (403, "permission_denied")
    assert domain_audit_count() == before


@pytest.mark.parametrize("selection", ["member", "foreign", "local"])
def test_d07_8_lookup_respects_native_and_claim_staff_authority_limits(role_world, selection):
    from apps.accounts import rbac, session_authority
    from apps.makerspaces.models import Makerspace
    staff = role_world.actors["event_manager"]
    selected = {"member": (), "foreign": (role_world.away.pk,), "local": (role_world.home.pk,)}[selection]
    token = session_authority.reset()
    try:
        session_authority.limit_staff_authority(staff, selected)
        rows = rbac.scope_by_action_or_local_staff(staff, rbac.Action.VIEW_INVENTORY,
                                                   Makerspace.objects.all(), field="pk")
        assert list(rows.values_list("pk", flat=True)) == ([role_world.home.pk] if selection == "local" else [])
        assert rbac.can(staff, rbac.Action.VIEW_INVENTORY, role_world.home.pk) is False
    finally:
        session_authority.restore(token)

