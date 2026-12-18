"""JOIN-D: optional staff approval of member-supplied card photos, and the "reprint needed" flag."""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("makerspaces", "0161_join_order_request_first")]

    operations = [
        migrations.AddField(
            model_name="membercard", name="photo_review_state",
            field=models.CharField(
                choices=[("none", "No review"), ("pending", "Pending"), ("approved", "Approved"),
                         ("rejected", "Rejected")], default="none", db_default="none", max_length=10),
        ),
        migrations.AddField(
            model_name="membercard", name="photo_review_note", field=models.TextField(blank=True, default="", db_default=""),
        ),
        migrations.AddField(
            model_name="membercard", name="photo_reviewed_at", field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="membercard", name="photo_reprint_needed", field=models.BooleanField(default=False, db_default=False),
        ),
        migrations.AddField(
            model_name="membercard", name="photo_reprint_marked_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddIndex(
            model_name="membercard",
            index=models.Index(fields=["makerspace", "photo_review_state"], name="membercard_photo_review_idx"),
        ),
    ]
