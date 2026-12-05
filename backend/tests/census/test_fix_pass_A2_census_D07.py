"""A2: transport, construction and refusal-oracle regressions from cfixA-3."""
import ast
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.http import HttpResponse, JsonResponse
from rest_framework import serializers

from tests.census.adapters.serializer_factory_D06 import World
from tests.census.inventory_census_D07 import answer

pytestmark = [pytest.mark.area_auth, pytest.mark.area_tenancy]


def test_middleware_json_keeps_its_exact_error_code_and_nonjson_is_not_decoded():
    assert answer(JsonResponse({"code": "space_read_only"}, status=423)) == (423, "space_read_only")
    assert answer(HttpResponse("BEGIN:VCALENDAR", content_type="text/calendar")) == (200, None)


def test_platform_chunk_refusal_uses_valid_offset_transport_before_authority(monkeypatch):
    from django.core.cache import cache
    from apps.tenant_migration.import_chunk_parser import OffsetChunkParser
    from tests.census import inventory_census_D07 as inventory
    op = SimpleNamespace(cls=SimpleNamespace(parser_classes=[OffsetChunkParser]), method="PATCH")
    client = SimpleNamespace(patch=Mock(return_value=JsonResponse({"code": "permission_denied"}, status=403)))
    monkeypatch.setattr(inventory, "url_for", lambda *_args: "/census/chunk")
    monkeypatch.setattr(inventory, "kwargs_for", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(cache, "clear", lambda: None)
    assert answer(inventory.send(client, op)) == (403, "permission_denied")
    client.patch.assert_called_once_with("/census/chunk", b"x",
        content_type="application/offset+octet-stream", HTTP_UPLOAD_OFFSET="0")


@pytest.mark.parametrize("expression", ['kwargs["pk"]', 'self.kwargs["pk"]',
                                        'self.kwargs.get("pk")', 'cls.kwargs.get("pk")'])
def test_bound_selector_discovery_sees_kwargs_without_accepting_another_key(expression):
    from tests.census.adapters.d07_source import uses
    node = ast.parse(expression, mode="eval").body
    assert uses(node, {"pk"}) is True
    assert uses(node, {"other_pk"}) is False


def test_queryset_helpers_resolve_the_model_without_executing_admission():
    from apps.admin_api import api_client_views
    from apps.apiclients.models import ApiClient
    from tests.census.adapters.d07_models import returned_model, selector_models
    # Executing either helper would require an actor/DB. Inspection must work
    # with their source alone and must not bypass or call any authority check.
    cls = api_client_views.ApiClientDetailView
    assert returned_model(cls.get_queryset, {"self": cls}) is ApiClient
    cls = api_client_views.ApiClientRotateSecretView
    assert selector_models(cls.post, "pk", cls) == {ApiClient}


@pytest.mark.parametrize("model_name,field_name,expected", [
    ("payments.Donation", "currency", "usd"),
    ("accounts.OidcProvider", "issuer", "https://example.com"),
    ("accounts.OidcProvider", "jwks_url", "https://example.com"),
])
def test_random_uniqueness_text_cannot_destroy_a_valid_model_field_sample(model_name, field_name, expected):
    from django.apps import apps
    from tests.census.adapters.d07_models import field_value
    model = apps.get_model(model_name)
    field = model._meta.get_field(field_name)
    value = field_value(model, field, World(), frozenset())
    assert value == expected
    field.run_validators(value)


def test_charfield_regex_validators_are_honoured_without_requiring_a_regexfield():
    from django.core.validators import RegexValidator
    from tests.census.adapters.d07_inputs import sample
    field = serializers.CharField(max_length=6, validators=[RegexValidator(r"^[A-Z0-9]{1,6}$")])
    value = sample(field, World(), "code")
    assert field.run_validation(value) == value
    assert value.isascii() and 1 <= len(value) <= 6


def test_generic_samples_pass_the_consumers_complete_validation():
    from apps.accounts.serializers_password_reset import ForgotPasswordRequestSerializer
    from apps.admin_api.api_client_serializers_clients import ApiClientSerializer
    from apps.evidence.serializers import EvidenceUrlRequestSerializer
    from apps.makerspaces.public_stats_settings_serializers import PublicStatsSettingsSerializer
    from tests.census.adapters.d07_inputs import payload
    for cls in (ForgotPasswordRequestSerializer, ApiClientSerializer,
                EvidenceUrlRequestSerializer, PublicStatsSettingsSerializer):
        body = payload(cls(), World())
        validator = cls(data=body)
        assert validator.is_valid() is True, (cls.__name__, validator.errors)
        assert validator.errors == {}


@pytest.mark.django_db
def test_units_and_card_revision_fixtures_have_real_workflow_paths_and_history():
    from apps.audit.models import AuditLog
    from apps.card_designs.models import CardDesign, CardDesignRevision
    from apps.makerspaces.models_member_units import MemberUnit
    from tests.census.adapters.d07_models import local_row
    world = World.seed()
    unit = local_row(MemberUnit, world)
    assert (unit.makerspace_id, unit.path, unit.level) == (world.space.pk, "/" + unit.code + "/", 0)
    assert AuditLog.objects.filter(action="member_unit.created", target_id=str(unit.pk)).count() == 1
    revision = local_row(CardDesignRevision, world)
    design = CardDesign.objects.get(pk=revision.design_id)
    assert (revision.revision, revision.document) == (design.revision, design.document)
    assert revision.revision == 2
    assert AuditLog.objects.filter(action="card_design.saved", target_id=str(design.pk)).count() == 1


@pytest.mark.django_db
def test_singleton_reuse_is_bound_to_the_exact_space_and_keeps_every_value():
    from apps.makerspaces.models import MakerspaceMembershipSettings
    from tests.census.adapters.d07_models import local_row
    from tests.return_helpers import make_space
    home, away = make_space("a2-singleton-home"), make_space("a2-singleton-away")
    home_row, _ = MakerspaceMembershipSettings.objects.get_or_create(makerspace=home)
    away_row, _ = MakerspaceMembershipSettings.objects.get_or_create(makerspace=away)
    before = list(MakerspaceMembershipSettings.objects.order_by("pk").values())
    assert local_row(MakerspaceMembershipSettings, World(space=home)).pk == home_row.pk
    assert local_row(MakerspaceMembershipSettings, World(space=away)).pk == away_row.pk
    assert list(MakerspaceMembershipSettings.objects.order_by("pk").values()) == before


@pytest.mark.parametrize("kind,empty", [("__nonempty_list__", []), ("__nonempty_page__",
    {"count": 0, "results": [], "next": None, "previous": None})])
def test_area_filter_requires_the_base_action_before_an_exact_empty_list(kind, empty):
    from tests.census.adapters.d07_authority import ALL, FILTER, verdict, REFUSED, FILTERED
    from tests.census.test_role_matrix_census_D07 import expectation
    policy = {(ALL, frozenset({"view_audit"})), (FILTER, frozenset({"manage_machines"}))}
    assert verdict(policy, "event_manager", {"manage_events"}) == REFUSED
    assert verdict(policy, "event_manager", {"view_audit", "manage_events"}) == FILTERED
    assert expectation(REFUSED, (200, None, (kind,))) == ((403, "permission_denied"), None)
    assert expectation(FILTERED, (200, None, (kind,))) == ((200, None), empty)


def test_d07_8_translates_only_the_reviewed_nonmember_concealment_shape():
    from tests.census.assertions_census_D07 import local_concealment, LocalConcealmentDefect
    row = ((403, "permission_denied"), (404, "not_found"), {"code": "not_found"})
    with pytest.raises(LocalConcealmentDefect), local_concealment({"event_manager": row}):
        assert False, "confirmed local inventory action concealment"
    for mismatches in ({"member": row}, {"event_manager": (row[0], (500, "internal_error"), {})}, {}):
        with pytest.raises(AssertionError) as failure, local_concealment(mismatches):
            assert False, "unrelated failure must remain red"
        assert type(failure.value) is AssertionError


def test_fixed_d07_8_inventory_commands_and_unreviewed_operations_have_no_xfail():
    from apps.admin_api.views_assets import InventoryAssetDetailView, InventoryAssetListView
    from apps.admin_api.views_inventory_products import InventoryDetailView
    from tests.census.test_role_matrix_census_D07 import role_case
    for cls in (InventoryAssetDetailView, InventoryDetailView):
        case = role_case(SimpleNamespace(cls=cls, method="PATCH", path="/census/pin"))
        assert list(case.marks) == []  # 1290 sweep: role_case now passes lists, so require no marks on the guarded PATCHes; backend/apps/admin_api/views_assets.py:82 and backend/apps/admin_api/views_inventory_products.py:127
    assert list(role_case(SimpleNamespace(cls=InventoryAssetListView, method="POST", path="/census/gap")).marks) == []  # 1290 sweep: role_case now passes lists for the synthetic POST on the list view; backend/apps/admin_api/views_assets.py:27
