from django.db import migrations, models


def backfill_document_metadata(apps, schema_editor):
    document_model = apps.get_model("maintenance", "MaintenanceLogDocument")
    documents = document_model.objects.using(schema_editor.connection.alias)
    image_and_pdf_types = {
        "pdf": "application/pdf", "jpg": "image/jpeg", "jpeg": "image/jpeg",
        "png": "image/png", "webp": "image/webp",
    }
    for document in documents.only("object_key", "log_id").iterator():
        extension = document.object_key.rpartition(".")[2].lower()
        if not extension or not extension.isascii() or not extension.isalnum():
            extension = "bin"
        documents.filter(pk=document.pk).update(
            original_filename=f"maintenance-log-{document.log_id}-doc-{document.pk}.{extension}",
            content_type=image_and_pdf_types.get(extension, "application/octet-stream"),
        )


class Migration(migrations.Migration):
    dependencies = [("maintenance", "0013_cost_currency")]

    operations = [
        migrations.AddField(
            model_name="maintenancelogdocument", name="original_filename",
            field=models.CharField(blank=True, default="", max_length=255), preserve_default=False,
        ),
        migrations.AddField(
            model_name="maintenancelogdocument", name="content_type",
            field=models.CharField(blank=True, default="", max_length=100), preserve_default=False,
        ),
        migrations.RunPython(backfill_document_metadata, migrations.RunPython.noop),
    ]
