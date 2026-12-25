"""The cash drawer's request and response shapes (re-exported by `serializers_staff`)."""

from rest_framework import serializers

from apps.payments.money import MONEY
from apps.payments.money_fields import MoneyField

from .models import ShopCashSession


class ShopCashOpenSerializer(serializers.Serializer):
    opening_float = MoneyField(**MONEY, min_value=0, help_text="Uses the space currency. Excess precision returns 400 "
                                                           "`invalid_amount_precision`.")


class ShopCashCloseSerializer(serializers.Serializer):
    counted_cash = MoneyField(**MONEY, min_value=0, help_text="Uses the drawer currency. Excess precision returns 400 "
                                                           "`invalid_amount_precision`.")
    note = serializers.CharField(max_length=300, allow_blank=True, required=False, default="")


class ShopCashSessionSerializer(serializers.ModelSerializer):
    expected_now = serializers.SerializerMethodField()
    may_confirm = serializers.SerializerMethodField(
        help_text="A waiting count this person may confirm: not their own, and they run the shop or its money.")

    class Meta:
        model = ShopCashSession
        fields = ("id", "status", "currency", "opening_float", "opened_by", "opened_at", "counted_cash",
                  "expected_cash", "variance", "note", "closed_by", "closing_at", "confirmed_by", "closed_at",
                  "expected_now", "may_confirm")

    def get_expected_now(self, session) -> str | None:
        from .services_cash import expected_cash
        return str(expected_cash(session)[0]) if session.status == ShopCashSession.Status.OPEN else None

    def get_may_confirm(self, session) -> bool:
        from apps.accounts import rbac
        from apps.makerspaces.member_unit_scope import holds_space_wide

        user = getattr(self.context.get("request"), "user", None)
        return bool(user and session.status == ShopCashSession.Status.CLOSING and user.pk != session.closed_by_id
                    and holds_space_wide(user, session.makerspace_id,
                                         (rbac.Action.MANAGE_SHOP, rbac.Action.RECORD_PAYMENT)))

    def to_representation(self, session):
        """A blind count (decision 2146): while the drawer is open, only shop or finance staff see what it should hold,
        and only for the whole space: the total adds up every unit's cash (decision 2304). While the count waits for
        its second person, staff limited to one unit see no totals of a colleague's drawer (decision 2342)."""
        from apps.accounts import rbac
        from apps.makerspaces.member_unit_scope import holds_space_wide

        data = super().to_representation(session)
        user = getattr(self.context.get("request"), "user", None)
        if session.status == ShopCashSession.Status.OPEN and not (user and holds_space_wide(
                user, session.makerspace_id, (rbac.Action.MANAGE_SHOP, rbac.Action.VIEW_FINANCE))):
            for name in ("expected_now", "expected_cash", "variance"):
                data.pop(name, None)
        elif session.status == ShopCashSession.Status.CLOSING and not (user and (
                user.pk in (session.opened_by_id, session.closed_by_id) or holds_space_wide(
                    user, session.makerspace_id, (rbac.Action.MANAGE_SHOP, rbac.Action.SELL_SHOP,
                                                  rbac.Action.RECORD_PAYMENT, rbac.Action.VIEW_FINANCE)))):
            for name in ("expected_cash", "counted_cash", "variance"):  # the count alone tells the takings too
                data.pop(name, None)
        return data
