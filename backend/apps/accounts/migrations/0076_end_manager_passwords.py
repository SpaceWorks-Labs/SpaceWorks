from django.db import migrations

from ._0076_manager_passwords import end_manager_passwords


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0075_ip_rules_ipv4_form"),
        ("apiclients", "0010_person_credentials"),
        ("audit", "0012_verification_requester_authority_choice"),
        ("integrations", "0064_whatsapp_binding_feature"),
        ("sessions", "0001_initial"),
        ("token_blacklist", "0013_alter_blacklistedtoken_options_and_more"),
    ]

    operations = [migrations.RunPython(end_manager_passwords, migrations.RunPython.noop)]
