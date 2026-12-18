from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("makerspaces", "0167_tenant_purge_object_receipt")]

    operations = [
        migrations.AddField(
            model_name="membershipterm", name="renewal_credit_review_at",
            field=models.DateTimeField(null=True, blank=True),
        ),
        migrations.AddField(
            model_name="volunteercredit", name="applied_renewal_term",
            field=models.ForeignKey(to="makerspaces.membershipterm", null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name="+"),
        ),
        migrations.AddField(
            model_name="volunteercredit", name="applied_renewal_currency",
            field=models.CharField(max_length=3, blank=True, default="", db_default=""),
        ),
    ]
