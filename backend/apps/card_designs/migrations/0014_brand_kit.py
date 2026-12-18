"""Card Studio (CARD-STUDIO-CANVA lane L4): the per-space brand kit (heading/body fonts, saved colours).

Chains off 0013 (re-chain if another lane has since added a later leaf)."""
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("card_designs", "0013_eraser_notice"),
    ]

    operations = [
        migrations.CreateModel(
            name="CardBrandKit",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("heading_font", models.CharField(blank=True, default="", max_length=64)),
                ("body_font", models.CharField(blank=True, default="", max_length=64)),
                ("saved_colours", models.JSONField(blank=True, default=list)),
                ("revision", models.PositiveIntegerField(default=1)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("makerspace", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,
                                                    related_name="card_brand_kit", to="makerspaces.makerspace")),
            ],
        ),
    ]
