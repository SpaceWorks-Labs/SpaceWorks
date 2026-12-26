"""Settling a price-drop open item asks for the rights that decide a refund case, view_finance and
record_payment over the whole space, and for the amount staff saw (decision 2349). Database-free."""
from contextlib import ExitStack
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import call, patch

from django.test import SimpleTestCase
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.accounts import rbac
from apps.makerspaces.models import Makerspace
from apps.payments import views_price_drop_items as views

BODY = {"registration_id": 9, "payment_id": 4, "amount": "20.00"}
RIGHTS = (rbac.Action.VIEW_FINANCE, rbac.Action.RECORD_PAYMENT)


class PriceDropSettleRouteTests(SimpleTestCase):
    def send(self, *, queue=None, rights=RIGHTS, whole_space=None, body=BODY):
        actor = SimpleNamespace(is_authenticated=True, pk=7)
        request = APIRequestFactory().post("/", body, format="json")
        force_authenticate(request, user=actor)
        with ExitStack() as patched:
            stub = lambda target, name, **kw: patched.enter_context(patch.object(target, name, **kw))
            stub(views.PriceDropOpenItemSettleView, "permission_classes", new=[])
            stub(views.PriceDropOpenItemSettleView, "throttle_classes", new=[])
            stub(views, "require_queue", side_effect=queue)
            stub(rbac, "is_space_manager_identity", return_value=False)
            stub(rbac, "can", side_effect=lambda _actor, action, _space: action in rights)
            wide = stub(views, "require_space_wide_any", side_effect=whole_space)
            stub(Makerspace.objects, "get", return_value="space")
            settle = stub(views.open_items, "settle")
            response = views.PriceDropOpenItemSettleView.as_view()(request, makerspace_id=3)
        return response, actor, wide, settle

    def test_a_finance_approver_for_the_whole_space_settles(self):
        response, actor, wide, settle = self.send()
        self.assertEqual(response.status_code, 204)
        self.assertEqual(wide.call_args_list, [call(actor, 3, (action,)) for action in RIGHTS])
        settle.assert_called_once_with(actor, "space", registration_id=9, payment_id=4, amount=Decimal("20.00"))

    def test_without_the_right_or_the_whole_space_nothing_is_settled(self):
        for refusal in ({"rights": ()}, {"rights": RIGHTS[:1]}, {"rights": RIGHTS[1:]},
                        {"whole_space": PermissionDenied()}, {"whole_space": [None, PermissionDenied()]}):
            response, *_, settle = self.send(**refusal)
            self.assertEqual(response.status_code, 403, refusal)
            settle.assert_not_called()

    def test_a_space_outside_the_persons_reach_is_not_found(self):
        response, *_, settle = self.send(queue=NotFound())
        self.assertEqual(response.status_code, 404)
        settle.assert_not_called()

    def test_the_amount_staff_saw_is_required(self):
        response, *_, settle = self.send(body={"registration_id": 9, "payment_id": 4})
        self.assertEqual(response.status_code, 400)
        settle.assert_not_called()
