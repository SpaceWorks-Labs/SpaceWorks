"""Clerk as a kind of `OidcProvider`, its encrypted client secret, and the default-OFF Clerk switch."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("accounts", "0067_account_profile_photo")]

    operations = [
        migrations.AlterField(
            model_name="oidcprovider",
            name="kind",
            field=models.CharField(
                choices=[("oidc", "OpenID Connect"), ("supabase", "Supabase Auth"),
                         ("firebase", "Firebase Auth"), ("clerk", "Clerk")],
                default="oidc", db_default="oidc", max_length=16,
            ),
        ),
        migrations.AddField(
            model_name="oidcprovider", name="client_secret",
            field=models.TextField(blank=True, default="", db_default=""),
        ),
        migrations.AddField(
            model_name="platformloginmethods", name="clerk_enabled",
            field=models.BooleanField(
                default=False, db_default=False,
                help_text=("Sign-in through the deployment's Clerk instance. Off until chosen at install "
                           "or switched on with manage.py set_login_methods; the Clerk application "
                           "itself is added under single sign-on providers."),
            ),
        ),
    ]
