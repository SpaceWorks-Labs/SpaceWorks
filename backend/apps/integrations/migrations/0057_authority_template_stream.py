from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("integrations", "0056_document_email_intent")]
    operations = [migrations.AlterField(model_name="emailtemplate", name="stream",
        field=models.CharField(max_length=16, choices=[
            ("hardware", "Hardware"), ("printing", "Printing"), ("events", "Events"),
            ("bookings", "Bookings"), ("maintenance", "Maintenance"), ("membership", "Membership"),
            ("devices", "Devices"), ("payments", "Payments"), ("stock", "Stock and procurement"),
            ("certifications", "Certifications"), ("accounts", "Staff authority"),
        ]))]
