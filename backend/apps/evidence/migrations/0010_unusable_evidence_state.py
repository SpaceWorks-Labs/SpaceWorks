from django.db import migrations, models


def back_to_unfinished(apps, schema_editor):
    """Going back: the older release knows no `unusable`; to it, the row is an expiry that did not finish.

    `last_error` keeps the reason, so going forward again ends in the same state after the same checks.
    """
    apps.get_model("evidence", "EvidenceObjectRetentionState").objects.using(
        schema_editor.connection.alias).filter(status="unusable").update(status="expiring")


class Migration(migrations.Migration):
    # One more final state (`unusable`): the choice, and the check constraint that has to allow it.
    dependencies = [("evidence", "0009_receipt_evidence_type")]

    operations = [
        migrations.AlterField(
            model_name="evidenceobjectretentionstate",
            name="status",
            field=models.CharField(
                choices=[("expiring", "Expiring"), ("expired", "Expired"), ("cleaning", "Cleaning"),
                         ("unusable", "Unusable")],
                default="expiring",
                max_length=16,
            ),
        ),
        migrations.RemoveConstraint(
            model_name="evidenceobjectretentionstate",
            name="ck_evidence_retention_terminal_state",
        ),
        migrations.AddConstraint(
            model_name="evidenceobjectretentionstate",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(claim_token__isnull=True, claimed_at__isnull=True,
                             object_expired_at__isnull=False, status="expired")
                    | models.Q(object_expired_at__isnull=True, status="expiring")
                    | models.Q(claim_token__isnull=True, claimed_at__isnull=True,
                               object_expired_at__isnull=True, status="unusable")
                    | (
                        models.Q(status="cleaning")
                        & (
                            models.Q(claim_token__isnull=True, claimed_at__isnull=True)
                            | models.Q(claim_token__isnull=False, claimed_at__isnull=False)
                        )
                    )
                ),
                name="ck_evidence_retention_terminal_state",
            ),
        ),
        # Last, so that it runs first on the way back, before the older check returns.
        migrations.RunPython(migrations.RunPython.noop, back_to_unfinished),
    ]
