"""Seed a Supabase Auth or Firebase Auth sign-in provider (decision 949). Idempotent.

Used by the installer's hybrid "Sign-in" answer and, with ``--from-env``, by cloud/provider hosting
at release (``IDENTITY_PROVIDER=supabase|firebase`` plus ``SUPABASE_URL`` or ``FIREBASE_PROJECT_ID``,
``FIREBASE_WEB_API_KEY``, ``FIREBASE_AUTH_DOMAIN``). Every value is a public identifier; nothing
secret is taken. A NEW row is created DISABLED: a superadmin enables it in /control/ after a test
sign-in. Running it again changes nothing, and it never re-points a provider people have linked.
"""

import os

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.hosted_idp_config import hosted_config_problem
from apps.accounts.models_oidc import OidcProvider, OidcProviderKind
from apps.accounts.oidc_provider_guards import oidc_change_refusal, proposed_row
from apps.audit.services import record

NAMES = {OidcProviderKind.SUPABASE: "Supabase", OidcProviderKind.FIREBASE: "Firebase"}
NOT_CHOSEN = {"", "none", "spaceworks", "local"}


def _env_options():
    kind = os.environ.get("IDENTITY_PROVIDER", "").strip().lower()
    if kind in NOT_CHOSEN:
        return None
    return {
        "kind": kind,
        # Each name read literally, so the deployment env-surface scanner sees both.
        "project": os.environ.get("SUPABASE_URL", "") if kind == "supabase" else os.environ.get("FIREBASE_PROJECT_ID", ""),
        "api_key": os.environ.get("FIREBASE_WEB_API_KEY", ""),
        "auth_domain": os.environ.get("FIREBASE_AUTH_DOMAIN", ""),
        "upstream": os.environ.get("IDENTITY_PROVIDER_UPSTREAMS", ""),
    }


class Command(BaseCommand):
    help = "Add (or confirm) a Supabase Auth or Firebase Auth sign-in provider. New rows start disabled."

    def add_arguments(self, parser):
        parser.add_argument("--from-env", action="store_true",
                            help="Read IDENTITY_PROVIDER and its settings from the environment; no-op when unset.")
        parser.add_argument("--kind", choices=("supabase", "firebase"))
        parser.add_argument("--project", default="", help="Supabase project URL, or Firebase project ID.")
        parser.add_argument("--api-key", default="", help="Firebase web API key (public).")
        parser.add_argument("--auth-domain", default="", help="Firebase auth domain, e.g. my-project.firebaseapp.com.")
        parser.add_argument("--upstream", default="", help="Comma list of upstream sign-in choices (default google).")
        parser.add_argument("--slug", default="", help="Provider slug (default: the kind).")
        parser.add_argument("--display-name", default="")

    def handle(self, *args, **options):
        if options["from_env"]:
            values = _env_options()
            if values is None:
                self.stdout.write("No hosted identity provider configured (IDENTITY_PROVIDER unset).")
                return
            if values["kind"] not in NAMES:
                raise CommandError("IDENTITY_PROVIDER must be supabase, firebase or none.")
            options = {**options, **values}
        kind = options["kind"]
        if kind not in NAMES:
            raise CommandError("Supply --kind supabase|firebase, or --from-env.")
        upstream = [item.strip() for item in (options["upstream"] or "google").split(",") if item.strip()]
        fields = {"kind": kind, "hosted_project": options["project"].strip(),
                  "firebase_api_key": options["api_key"].strip() if kind == "firebase" else "",
                  "firebase_auth_domain": options["auth_domain"].strip().lower() if kind == "firebase" else "",
                  "upstream_providers": upstream}
        slug = options["slug"] or kind
        problem = hosted_config_problem(OidcProvider(**fields))
        if problem:
            raise CommandError(problem)
        with transaction.atomic():
            stored = OidcProvider.objects.select_for_update().filter(slug=slug).first()
            if stored is None:
                row = OidcProvider(slug=slug, display_name=options["display_name"] or NAMES[kind],
                                   is_enabled=False, **fields)
                row.save()
                record(None, "platform.oidc_provider_saved", target=row,
                       meta={"via": "command", "created": True, "changed_fields": sorted(fields)})
                self.stdout.write(self.style.SUCCESS(
                    f"Added {NAMES[kind]} sign-in as '{slug}' (disabled). Enable it in /control/ after a test sign-in."))
                return
            proposed = proposed_row(stored, fields)
            changed = sorted(name for name in (*fields, "issuer", "jwks_url", "client_id")
                             if getattr(proposed, name) != getattr(stored, name))
            if not changed:
                self.stdout.write(f"{NAMES[kind]} sign-in '{slug}' is already configured; nothing changed.")
                return
            if stored.kind != kind and stored.kind == OidcProviderKind.OIDC:
                raise CommandError(f"A generic OIDC provider already uses the slug '{slug}'; pass --slug.")
            refusal = oidc_change_refusal(stored, proposed)
            if refusal:
                raise CommandError(refusal)
            for name in fields:
                setattr(stored, name, fields[name])
            stored.save()
            record(None, "platform.oidc_provider_saved", target=stored,
                   meta={"via": "command", "created": False, "changed_fields": changed})
        self.stdout.write(self.style.SUCCESS(f"Updated {NAMES[kind]} sign-in '{slug}': {', '.join(changed)}."))
