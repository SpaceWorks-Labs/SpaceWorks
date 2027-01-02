from django.db import migrations, models


class Migration(migrations.Migration):
    """Decision 2147: only OPEN drawers are unique; a drawer awaiting its second check is not."""

    dependencies = [("shop", "0008_stock_movement_delete_guard")]

    operations = [
        migrations.RemoveConstraint(model_name="shopcashsession", name="shop_cash_session_one_open"),
        migrations.AddConstraint(
            model_name="shopcashsession",
            constraint=models.UniqueConstraint(
                condition=models.Q(status="open"), fields=("makerspace",), name="shop_cash_session_one_open"),
        ),
    ]
