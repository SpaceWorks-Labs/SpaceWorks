# apiclients

## Owns

Credentials for programs instead of browsers: HMAC-signed API clients, personal access tokens and OAuth apps, plus the
registry that gives every protected route its scope.

Entry points for other apps: `scope_registry.lookup`, `scope_registry.resolve_target_once`, `scope_registry.classify`.

## Main models

`ApiClient`, `ApiClientImportApproval`, `ApiKeyRequest`, `OAuthAppRegistration`, `OAuthConsent`,
`PersonalAccessToken`.

## API routes and permission actions

| Route group | Routes | Actions its views check |
| --- | --- | --- |
| `/api/v1/auth/connected-apps` | 2 | no staff action named in the view |
| `/api/v1/admin/makerspace/{makerspace_id}/oauth-apps` | 1 | no staff action named in the view |
| `/api/v1/admin/oauth-apps/{pk}` | 1 | no staff action named in the view |
| `/api/v1/auth/access-token-scopes` | 1 | no staff action named in the view |
| `/api/v1/auth/access-tokens` | 1 | no staff action named in the view |
| `/api/v1/auth/access-tokens/{pk}` | 1 | no staff action named in the view |
| `/api/v1/auth/oauth` | 1 | no staff action named in the view |
| `/api/v1/oauth/authorize` | 1 | no staff action named in the view |
| `/api/v1/oauth/introspect` | 1 | no staff action named in the view |
| `/api/v1/oauth/revoke` | 1 | no staff action named in the view |
| `/api/v1/oauth/token` | 1 | no staff action named in the view |

The full list, with request and response shapes, is the OpenAPI schema at `/schema/`. A route without a staff action
is public, belongs to the signed-in person, is superadmin-only, or checks its authority deeper in a service: read the
view.

## Background tasks and schedules

| Scheduled task | When |
| --- | --- |
| `flush_api_client_usage_task` | every minute |

How each one behaves is in [background jobs](../../../docs/architecture/background-jobs.md).

## Signals sent and received

Sends none of its own. Receives none.

## Settings, module and capability keys

- Module keys: none of its own.
- Settings read: `API_CLIENT_ENC_KEY`, `EMAIL_PROVIDER_WEBHOOKS_ENABLED`, `HMAC_PROTECTED_PATH_PREFIXES`,
`INTEGRATION_READ_RATE`, `OAUTH2_PROVIDER_APPLICATION_MODEL`, `PERSON_CREDENTIAL_RATE_PER_MINUTE`,
`PUBLIC_APP_BASE_URL`, `SPACEWORKS_DEPLOYMENT_PROFILE`. Meanings are in the [environment
reference](../../../docs/environment-reference.md).

## Constants

Its limits: `MAX_ACTIVE_TOKENS` (50), `BUCKET_TTL_SECONDS` (172,800).

## Calls

`accounts`, `admin_api`, `audit`, `backup`, `core`, `events`, `hardware_requests`, `integrations`, `machines`,
`makerspaces`, `managed_hosting`, `operations`, `separability`, `tenant_migration`.

## Called by

`accounts`, `admin_api`, `backup`, `bookings`, `events`, `hardware_requests`, `id_programmes`, `inventory`,
`machines`, `maintenance`, `makerspaces`, `notifications`, `openapi_contract`, `operations`, `organizations`,
`payments`, `presence`, `shop`, `tenant_migration`.

## When its module is off

The app cannot be left out of a deployment (API clients, personal tokens and OAuth apps authenticate requests).

## Tests

`backend/tests/apiclients/`.

Run them with `./scripts/dev.sh test --area auth`.
