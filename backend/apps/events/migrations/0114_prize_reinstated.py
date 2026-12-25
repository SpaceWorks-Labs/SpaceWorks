"""Decision 2354: an outcome says when a team was reinstated, so a winner paid before gets a fresh claim window."""
from django.db import migrations, models
from django.db.models import Q

KINDS = ("fulfilled", "sponsor_paid", "forfeited", "recovery_opened", "recovery_repaid", "recovery_waived", "reinstated")
CLOSING = ("recovery_repaid", "recovery_waived")


class Migration(migrations.Migration):
    dependencies = [("events", "0113_prize_payout_replaces")]

    operations = [
        migrations.AlterField(model_name="hackathonprizeoutcome", name="kind",
                              field=models.CharField(max_length=16, choices=[(v, v) for v in KINDS])),
        migrations.RemoveConstraint(model_name="hackathonprizeoutcome", name="ev_prize_outcome_kind"),
        migrations.RemoveConstraint(model_name="hackathonprizeoutcome", name="ev_prize_outcome_resolves"),
        migrations.RemoveConstraint(model_name="hackathonprizeoutcome", name="ev_prize_outcome_subject"),
        migrations.AddConstraint(model_name="hackathonprizeoutcome", constraint=models.CheckConstraint(
            condition=Q(kind__in=KINDS), name="ev_prize_outcome_kind")),
        migrations.AddConstraint(model_name="hackathonprizeoutcome", constraint=models.CheckConstraint(
            condition=(Q(kind__in=CLOSING, resolves__isnull=False) | Q(kind="reinstated")
                       | (~Q(kind__in=(*CLOSING, "reinstated")) & Q(resolves__isnull=True))),
            name="ev_prize_outcome_resolves")),
        migrations.AddConstraint(model_name="hackathonprizeoutcome", constraint=models.CheckConstraint(
            condition=Q(award__isnull=False) | (Q(payout__isnull=False) & Q(
                kind__in=("recovery_opened", *CLOSING, "reinstated"))), name="ev_prize_outcome_subject")),
    ]
