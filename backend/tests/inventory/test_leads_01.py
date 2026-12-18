from unittest.mock import patch

from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings

from apps.inventory.management.commands.seed_demo import Command, Makerspace, User


class InventoryLeadTests(SimpleTestCase):
    @override_settings(DEBUG=True, DEMO_SEED_FRESH_ONLY=True)
    def test_fresh_only_demo_seed_refuses_existing_accounts_or_stock_tenants(self):
        for has_user, has_space in ((True, False), (False, True)):
            with (
                self.subTest(has_user=has_user, has_space=has_space),
                patch.object(User.objects, "filter") as users,
                patch.object(Makerspace.objects, "filter") as spaces,
                patch.object(Command, "_seed") as seed,
                self.assertRaisesMessage(CommandError, "a demo account or space already exists"),
            ):
                users.return_value.exists.return_value = has_user
                spaces.return_value.exists.return_value = has_space
                Command().handle(password="unused")
            seed.assert_not_called()

    def test_upcoming_event_publication_changes_the_current_stats_key(self):
        from types import SimpleNamespace

        from apps.inventory import public_stats_cache as cache, public_stats_events as events

        space = SimpleNamespace(pk=3, enabled_modules=["events"], enabled_features=[])
        with (
            patch("apps.makerspaces.editions.current_edition", return_value=SimpleNamespace(key="full")),
            patch("apps.makerspaces.editions.public_surface_available", return_value=True),
            patch("apps.makerspaces.platform.module_enabled", return_value=True),
            patch("apps.makerspaces.public_stats_settings.read_config", return_value={"sections": ["events"]}),
            patch.object(events, "listed_upcoming") as listed,
        ):
            cards = listed.return_value.values_list.return_value
            cards.__getitem__.return_value = [(10, "public", "Now listed", 1, 3, "", "", [])]
            with_event = cache._key(space)
            cards.__getitem__.return_value = []
            self.assertNotEqual(cache._key(space), with_event)

    @override_settings(PUBLIC_INVENTORY_SORT_VISIBLE_ONLY=True)
    def test_private_stock_does_not_enter_opt_in_public_ordering(self):
        from types import SimpleNamespace
        from apps.inventory import views

        space = Makerspace(pk=3)
        view = views.PublicInventoryListView()
        view.kwargs = {"makerspace_slug": "demo"}
        view.request = SimpleNamespace(user=object(), query_params={"sort": "most_used"})
        with (
            patch.object(views, "get_public_makerspace", return_value=space),
            patch.object(views, "require_public_catalogue"),
            patch("apps.groupings.eligibility.require"),
            patch("apps.groupings.eligibility.denied_item_ids", return_value=[]),
            patch.object(views, "with_expected_back", side_effect=lambda rows, _: rows),
            patch.object(views, "servable_queryset", side_effect=lambda rows, **_: rows),
        ):
            query = view.get_queryset().query
        metric = query.annotations["public_sort_metric"]
        self.assertEqual(metric.default.value, 0)
        sql, params = query.sql_with_params()
        self.assertIn("CASE WHEN", sql)
        self.assertIn("exact_count", params)
        self.assertIn('"inventory_inventoryproduct"."show_public_count"', sql)

    def test_core_external_qr_gate_keeps_existing_default_and_supports_opt_in(self):
        from contextlib import nullcontext
        from types import SimpleNamespace

        from rest_framework.exceptions import NotFound

        from apps.boxes import api_views_external as external

        request = SimpleNamespace(user=SimpleNamespace(access_status=User.AccessStatus.ACTIVE, pk=1), data={})
        maker = SimpleNamespace(pk=4)
        def require_module(_maker, module):
            if module == "asset_units":
                raise NotFound()
        with (
            patch.object(external, "ExternalQrAssignSerializer") as incoming,
            patch.object(external, "makerspace_for_action", return_value=maker),
            patch.object(external, "require_module", side_effect=require_module),
            patch.object(external, "require_module_locked", return_value=maker),
            patch.object(external.transaction, "atomic", return_value=nullcontext()),
            patch.object(external, "target_for", return_value=("asset", object())),
            patch.object(external, "assign_external_qr", return_value=(object(), True)) as assign,
            patch.object(external, "QrCodeSerializer"),
            patch.object(external, "qr_target_payload"),
        ):
            incoming.return_value.validated_data = {"makerspace_id": maker.pk, "value": "label", "asset_id": 5}
            with override_settings(EXTERNAL_UNIT_QR_REQUIRES_ASSET_UNITS=True):
                with self.assertRaises(NotFound) as raised:
                    external.ExternalQrAssignView().post(request)
                self.assertEqual((raised.exception.status_code, raised.exception.get_codes()), (404, "not_found"))
                assign.assert_not_called()
            with override_settings(EXTERNAL_UNIT_QR_REQUIRES_ASSET_UNITS=False):
                result = external.ExternalQrAssignView().post(request)
                self.assertEqual(result.status_code, 201)
                assign.assert_called_once()
