"""FEAT-RENEWAL: explicit per-plan payment mode, renewal conditions and the held-renewal stamps.

Existing plans are mapped to the mode their current fields already imply, so no plan changes behaviour:
a plan that charges nothing anywhere (new price, renewal price and joining fee all zero) becomes `free`;
every other plan stays `online_or_hand`, which is exactly what it did before.
"""
import django.core.validators
from django.db import migrations, models
from django.db.models import Q


def map_modes(apps, schema_editor):
    Plan = apps.get_model("makerspaces", "MembershipPlan")
    Settings = apps.get_model("makerspaces", "MakerspaceMembershipSettings")
    Space = apps.get_model("makerspaces", "Makerspace")
    # `settings_for` seeds a missing or unconfigured row from the space's legacy dues, so a space without one owes that.
    space_fee = {pk: dues or 0 for pk, dues in Space.objects.values_list("pk", "membership_dues_amount")}
    space_fee.update({row["makerspace_id"]: row["joining_fee"] or 0
                      for row in Settings.objects.filter(configured=True).values("makerspace_id", "joining_fee")})
    free_ids = []
    for plan in Plan.objects.all().only("id", "makerspace_id", "amount", "renewal_amount", "joining_fee", "rejoin_rule"):
        renewal = plan.amount if plan.renewal_amount is None else plan.renewal_amount
        fee = space_fee.get(plan.makerspace_id, 0) if plan.joining_fee is None else plan.joining_fee
        if plan.rejoin_rule == "never":
            fee = 0
        if plan.amount <= 0 and renewal <= 0 and fee <= 0:
            free_ids.append(plan.pk)
    if free_ids:
        Plan.objects.filter(pk__in=free_ids).update(payment_mode="free")


class Migration(migrations.Migration):

    dependencies = [("makerspaces", "0158_guardian_consent_append_only")]

    operations = [
        migrations.AddField("membershipplan", "payment_mode", models.CharField(
            choices=[("free", "Free"), ("online_or_hand", "Paid online or in hand"), ("hand_only", "Paid in hand only")],
            default="online_or_hand", max_length=16)),
        migrations.AddField("membershipplan", "payment_instructions",
                            models.TextField(blank=True, default="", max_length=1000)),
        migrations.AddField("membershipplan", "renewal_requires_approval", models.BooleanField(default=False)),
        migrations.AddField("membershipplan", "renewal_reask_answers", models.BooleanField(default=False)),
        migrations.AddField("membershipplan", "renewal_reask_photo", models.BooleanField(default=False)),
        migrations.AddField("membershipplan", "renewal_extra_grace_days", models.PositiveSmallIntegerField(
            default=0, validators=[django.core.validators.MaxValueValidator(365)])),
        migrations.AddField("membershipplan", "renew_into",
                            models.JSONField(blank=True, default=None, null=True)),
        migrations.AddField("membershipterm", "renewal_held_at", models.DateTimeField(blank=True, null=True)),
        migrations.AddField("membershipterm", "renewal_approved_at", models.DateTimeField(blank=True, null=True)),
        migrations.AddField("membershipterm", "renewal_reasked_at", models.DateTimeField(blank=True, null=True)),
        migrations.AddConstraint("membershipplan", models.CheckConstraint(
            condition=Q(payment_mode__in=["free", "online_or_hand", "hand_only"]),
            name="membership_plan_payment_mode_valid")),
        migrations.RunPython(map_modes, migrations.RunPython.noop),
    ]
