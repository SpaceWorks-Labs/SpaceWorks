"""Django app, middleware, database and authentication configuration."""

from config.settings_runtime import (
    BASE_DIR, DATABASE_CONNECTION_MODE as _DATABASE_CONNECTION_MODE, ImproperlyConfigured,
    SPACEWORKS_DEPLOYMENT_MODE, SYSTEM_LOCALE, TRUSTED_PROXY_COUNT, django_languages, env,
    tombstoned_app_labels,
)

INSTALLED_APPS = [
    "unfold",
    "unfold.contrib.filters",
    "django.contrib.admin",
    "django.contrib.auth",
    "axes",
    "django.contrib.contenttypes",
    "django.contrib.postgres",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
    "corsheaders",
    "storages",
    "apps.accounts",
    "apps.makerspaces",
    "apps.organizations",
    "apps.payments",
    # The provider rail's surfaces, separable from the ledger above.
    "apps.payments_rail",
    "apps.presence",
    "apps.encryption",
    "apps.apiclients",
    "apps.boxes",
    "apps.inventory",
    "apps.hardware_requests",
    "apps.printing",
    "apps.audit",
    "apps.evidence",
    "apps.warranty",
    "apps.admin_api",
    "apps.data_export",
    "apps.integrations",
    "apps.operations",
    "apps.procurement",
    "apps.notifications",
    "apps.backup",
    "apps.machines",
    "apps.events",
    "apps.event_reimbursements",
    "apps.bookings",
    "apps.maintenance",
    "apps.roadmap",
    "apps.tenant_migration",
    # Enrolled printers/label printers (phase 7a); separable.
    "apps.devices",
    # Managed-platform hosting requests; inert on self-host.
    "apps.hosting_requests",
    # Release 2 L3: the shared card engine (designs, rendering, jobs, verify, wallet); core.
    "apps.card_designs",
    # Release 2 L3: organisation ID programmes; separable, switched by membership.id_programmes.
    "apps.id_programmes",
    # Decision 960: member groupings (core: a staff scope narrows authority, so it is never tombstoned).
    "apps.groupings",
    # JOIN-B (975/9): tests and quizzes on the form engine (core: attempts hold encrypted PII and grant training).
    "apps.forms_quiz",
    # Join package: durable member answers + "complete your details" (core: encrypted personal data).
    "apps.member_answers",
    # Lane L8 (#75d/#120): the Postgres row-level-security backstop (core, never tombstoned).
    "apps.tenant_rls",
    # Release 2 L22: the per-space shop; separable, switched by the `shop` module key.
    "apps.shop",
    # Lane L25 (#163B): per-space read-only analytics logins and Metabase embedding.
    "apps.analytics",
    # #185: superadmin space controls (suspend, read-only, schedules, announcements); core.
    "apps.space_controls",
    # #187A: the managed-hosting limiter (plans, trials, hosting billing); OFF unless
    # MANAGED_PLANS_ENABLED, and then only on a managed deployment.
    "apps.managed_hosting",
    # Must stay LAST. Django calls ready() in this order, so being last is what
    # guarantees every other app has registered before finalize() freezes the
    # separability registries.
    "apps.separability",
]

# App labels whose runtime surfaces this deployment does not ship: no URLs, no admin
# registration, no sidebar entry, no OpenAPI paths. Rows and migrations are retained,
# and so is the retention registry, so nothing becomes unpurgeable or unencryptable.
# Deployment-scoped rather than per-tenant, because URL routing and the schema are
# process-global. App labels, not module keys -- one app can own several keys.
# A label naming a core module's app is refused at startup (separability.E007).
TOMBSTONED_APPS = tombstoned_app_labels()

MIDDLEWARE = [
    # The recovery gate stays FIRST -- it must refuse a request before any other layer
    # can act on it, and tests/backup/test_recovery_gate.py pins that position.
    "apps.backup.middleware.DeploymentRecoveryGateMiddleware",
    # Second, so it still wraps every view that could log a calendar-feed bearer token.
    "apps.events.middleware.CalendarFeedLogRedactionMiddleware",
    # Binds the per-request correlation id before any layer below can log. The two gates
    # above refuse without logging through it; that is the accepted cost of their position.
    "config.request_id.RequestIdMiddleware",
    # Phase 8 i18n: a fresh locale context per request, OUTSIDE every layer below that can
    # answer early, so no refusal inherits another request's locale (config/locale_context.py).
    "config.locale_context.LocaleContextResetMiddleware",
    # Decisions 2402, 2403: over 1 MiB only on the listed upload routes, never over 10 MiB.
    "apps.core.request_limit.RequestSizeLimitMiddleware",
    # #189/#191: with CONTROL_PLANE_PROXY off, /control/ answers only the server and its
    # SSH tunnel; the public origin gets a plain 404 before any session or login layer runs.
    "config.control_plane_access.ControlPlaneReachMiddleware",
    # Clears the per-request native-session marker (accounts.native_session).
    "apps.accounts.native_session.NativeSessionContextMiddleware",
    "apps.tenant_migration.middleware.SourceMigrationGateMiddleware",
    "apps.makerspaces.middleware.TenantHostValidationMiddleware",
    "config.cloud_settings.forwarded_host.TrustedForwardedHostMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "apps.accounts.social_csp.SocialCspMiddleware",
    "csp.middleware.CSPMiddleware",
    "config.admin_access.AdminCspEvalMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    # After sessions, before CommonMiddleware (Django's required placement); the explicit
    # X-SpaceWorks-Locale choice is re-applied right after it.
    "django.middleware.locale.LocaleMiddleware",
    "config.locale_context.ExplicitLocaleMiddleware",
    "apps.operations.download_slots.ArchiveDownloadSlotMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "apps.inventory.middleware.FrontendHMACMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "config.admin_access.AdminSuperuserOnlyMiddleware",
    # Decision 2403: a large admin upload needs a signed-in console session before the form is read.
    "apps.core.request_limit.ControlPlaneUploadMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # Platform IP rules, automatic blocks and Turnstile on sign-in views only (S-C); before
    # axes so a refused request never reaches a credential check.
    "apps.accounts.ip_guard_middleware.LoginIPGuardMiddleware",
    "apps.tenant_migration.middleware.SourceMigrationRefusalMiddleware",
    "axes.middleware.AxesMiddleware",
    # Masks tenant PII for a superadmin inside a space's staff routes (owner decision #115).
    "apps.accounts.platform_tenant_pii.PlatformTenantPiiMiddleware",
    # Counts-only api_client channel analytics, on the way out (accounts/channel_middleware.py).
    "apps.accounts.channel_middleware.ChannelUsageMiddleware",
    # #185/#195: one request's superadmin admission to paused spaces (set after authentication).
    "apps.makerspaces.middleware.ServabilityScopeMiddleware",
    # --- lane L8: binds each request's RLS scope once its route is resolved; LAST so every
    # other layer's own lookups run unbound. Views still scope through rbac (backstop only).
    "apps.tenant_rls.middleware.TenantRlsBoundaryMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {"default": env.db()}
# Persistent connections by default: gunicorn's worker processes otherwise open and close
# a Postgres connection per request. Transaction-mode poolers (Supabase :6543, PgBouncer)
# hand back a different server connection each time, so deployments on one set
# CONN_MAX_AGE=0 explicitly -- .env.production.example and docs/deploy-production.md do.
DATABASES["default"]["CONN_MAX_AGE"] = env.int("CONN_MAX_AGE", default=60)
DATABASES["default"]["CONN_HEALTH_CHECKS"] = env.bool("CONN_HEALTH_CHECKS", default=True)
DATABASES["default"]["DISABLE_SERVER_SIDE_CURSORS"] = env.bool(
    "DISABLE_SERVER_SIDE_CURSORS", default=False
)
if SPACEWORKS_DEPLOYMENT_MODE == "managed":
    from config.cloud_settings.wiring import managed_database
    DATABASES["default"] = managed_database(DATABASES["default"], env)

# Choose a profile per process. Maintenance and pooled connections must not
# accidentally inherit the web budget through shared deployment environment.
DB_TIMEOUT_PROFILE = env("DB_TIMEOUT_PROFILE", default="existing")
_timeout_profiles = {"web": (20000, 5000, 30000), "maintenance": (3600000, 60000, 0)}
if DB_TIMEOUT_PROFILE != "existing":
    if DB_TIMEOUT_PROFILE not in _timeout_profiles:
        raise ImproperlyConfigured("DB_TIMEOUT_PROFILE must be existing, web, or maintenance.")
    database = DATABASES["default"]
    if _DATABASE_CONNECTION_MODE != "direct" or database["ENGINE"] != "django.db.backends.postgresql":
        raise ImproperlyConfigured("DB_TIMEOUT_PROFILE requires a direct PostgreSQL connection.")
    statement_default, lock_default, idle_default = _timeout_profiles[DB_TIMEOUT_PROFILE]
    DB_STATEMENT_TIMEOUT_MS = env.int("DB_STATEMENT_TIMEOUT_MS", default=statement_default)
    DB_LOCK_TIMEOUT_MS = env.int("DB_LOCK_TIMEOUT_MS", default=lock_default)
    DB_IDLE_TRANSACTION_TIMEOUT_MS = env.int("DB_IDLE_TRANSACTION_TIMEOUT_MS", default=idle_default)
    if not (0 < DB_LOCK_TIMEOUT_MS < DB_STATEMENT_TIMEOUT_MS <= 2147483647
            and 0 <= DB_IDLE_TRANSACTION_TIMEOUT_MS <= 2147483647):
        raise ImproperlyConfigured("Invalid PostgreSQL timeout values in milliseconds.")
    options = database.setdefault("OPTIONS", {})
    options["options"] = (
        f"{options.get('options', '')} -c statement_timeout={DB_STATEMENT_TIMEOUT_MS}"
        f" -c lock_timeout={DB_LOCK_TIMEOUT_MS}"
        f" -c idle_in_transaction_session_timeout={DB_IDLE_TRANSACTION_TIMEOUT_MS}"
    ).strip()

SPACEWORKS_HOST_MARKER_PATH = env(
    "SPACEWORKS_HOST_MARKER_PATH",
    default="/run/spaceworks-host/restore-marker.json",
)
BACKUP_PRODUCER_CAPABILITY_MARKER_PATH = env(
    "BACKUP_PRODUCER_CAPABILITY_MARKER_PATH",
    default="/run/spaceworks-host/producer-capability.json",
)
BACKUP_PRODUCER_PRIVILEGED_SCRIPTS_DIR = env(
    "BACKUP_PRODUCER_PRIVILEGED_SCRIPTS_DIR",
    default="/run/spaceworks-privileged-scripts",
)
BACKUP_PRODUCER_ENTRYPOINT_PATH = env(
    "BACKUP_PRODUCER_ENTRYPOINT_PATH",
    default="/app/scripts/spaceworks_entrypoint.py",
)
BACKUP_PRODUCER_MIGRATIONS_DIR = env(
    "BACKUP_PRODUCER_MIGRATIONS_DIR",
    default=str(BASE_DIR / "apps"),
)

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
    # Last, so the cheap local checks run first: HIBP k-anonymity, fail-open (S-C).
    {
        "NAME": "apps.accounts.password_breach.BreachedPasswordValidator",
    },
]

# Phase 8 i18n: one code-defined locale registry (config/supported_locales.json), never an
# env read. German ships beside English and an untranslated text shows in English;
# docs/i18n.md covers adding a language.
LANGUAGE_CODE = SYSTEM_LOCALE
LANGUAGES = django_languages()
LOCALE_PATHS = [BASE_DIR / "locale"]
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "accounts.User"
ACCOUNT_DELETION_RETENTION_DAYS = env.int("ACCOUNT_DELETION_RETENTION_DAYS", default=90)
# PostgreSQL supports 63-character identifiers. The approved Maintenance schema
# intentionally uses a 32-character descriptive index name.
SILENCED_SYSTEM_CHECKS = ["models.E034"]

AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesStandaloneBackend",
    "apps.accounts.auth_backends.SpaceWorksModelBackend",
]

AXES_FAILURE_LIMIT = env.int("AXES_FAILURE_LIMIT", default=5)
AXES_COOLOFF_TIME = 1
AXES_RESET_ON_SUCCESS = True
# Axes hooks Django's authenticate(), so it covers BOTH the admin session login and
# the SimpleJWT staff login (apps/accounts LoginView) - intentional brute-force lockout
# on top of that view's DRF rate throttle. The nested list makes the lockout key the
# COMBINATION of ip_address+username (AND), not either alone (OR): repeated failures
# against a known username from other IPs can't lock that account out (no username DoS).
AXES_LOCKOUT_PARAMETERS = [["ip_address", "username"]]
AXES_ENABLED = env.bool("AXES_ENABLED", default=True)
# django-axes 8 names this setting AXES_IPWARE_PROXY_COUNT. Keep its declared
# topology tied to DRF's and use the shared resolver below so the two protections
# cannot interpret an X-Forwarded-For chain differently.
AXES_IPWARE_PROXY_COUNT = TRUSTED_PROXY_COUNT
AXES_CLIENT_IP_CALLABLE = "config.client_ip.get_axes_client_ip"
# Only the platform superadmin's own username from an ALLOW-listed address is exempt (S-C).
AXES_WHITELIST_CALLABLE = "apps.accounts.ip_rules.axes_whitelisted"
