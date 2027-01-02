"""Supabase Auth and Firebase Auth as kinds of `OidcProvider`, plus the single-use token ledger.

Additive only: every existing provider row becomes kind ``oidc`` with blank hosted fields, which
is exactly how it already behaved.
"""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("accounts", "0065_optional_notice_events")]

    operations = [
        migrations.AddField(
            model_name="oidcprovider",
            name="kind",
            field=models.CharField(
                choices=[("oidc", "OpenID Connect"), ("supabase", "Supabase Auth"), ("firebase", "Firebase Auth")],
                default="oidc", db_default="oidc", max_length=16,
            ),
        ),
        migrations.AddField(
            model_name="oidcprovider", name="hosted_project",
            field=models.CharField(blank=True, default="", db_default="", max_length=255),
        ),
        migrations.AddField(
            model_name="oidcprovider", name="firebase_api_key",
            field=models.CharField(blank=True, default="", db_default="", max_length=128),
        ),
        migrations.AddField(
            model_name="oidcprovider", name="firebase_auth_domain",
            field=models.CharField(blank=True, default="", db_default="", max_length=255),
        ),
        migrations.AddField(
            model_name="oidcprovider", name="upstream_providers",
            field=models.JSONField(blank=True, default=list, db_default=[]),
        ),
        migrations.CreateModel(
            name="HostedIdpConsumedToken",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("provider", models.CharField(max_length=64)),
                ("token_sha256", models.CharField(max_length=64, unique=True)),
                ("consumed_at", models.DateTimeField(auto_now_add=True)),
                ("expires_at", models.DateTimeField(db_index=True)),
            ],
            options={"verbose_name": "consumed hosted sign-in token"},
        ),
    ]
