from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("card_designs", "0014_brand_kit")]

    operations = [
        migrations.AlterField(
            model_name="cardjob",
            name="kind",
            field=models.CharField(
                choices=[
                    ("bulk_sheet", "Print sheets (PDF)"),
                    ("bulk_per_person", "One PDF per person"),
                    ("zip", "ZIP of card PDFs"),
                    ("email", "Email cards"),
                    ("programme_invites", "Send programme invitations"),
                    ("wallet_issue", "Issue wallet pass"),
                    ("wallet_update", "Update wallet passes"),
                    ("photo_cleanup", "Photo background clean-up"),
                ],
                max_length=20,
            ),
        ),
    ]
