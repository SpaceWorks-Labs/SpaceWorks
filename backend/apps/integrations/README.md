# integrations

## Owns

Everything that leaves the system as a message: email, Telegram, Slack, Mattermost, Discord, SMS, WhatsApp, native
push and signed webhooks. It holds the encrypted channel settings, templates, the durable outbox and the delivery
logs.

Entry points for other apps: `notification_outbox.emit`, `notification_sources.register_source`,
`link_webhooks.link_webhook`.

## Main models

`NotificationDestination`, `ChannelConfiguration`, `EmailLog`, `NotificationDelivery`, `NotificationEndpoint`,
`NotificationRecipient`, `PushDevice`, `MessagingDelivery`, `MessagingSenderIdentity`, `NotificationDeliveryLog`,
`NotificationEnvelope`, `ChatTemplate`. The app has 56 models in all; these are the ones other tables refer to most.

## API routes and permission actions

| Route group | Routes | Who may call it |
| --- | --- | --- |
| `/api/v1/admin/platform` | 9 | superadmin |
| `/api/v1/integrations/makerspace/{makerspace_id}/personal` | 6 | decided in the view, by space, record or role: see [notification_api_delivery.py](notification_api_delivery.py), [notification_api_personal.py](notification_api_personal.py) |
| `/api/v1/integrations/makerspace/{makerspace_id}/whatsapp` | 4 | decided in the view, by space, record or role: see [notification_wa_meta_views.py](notification_wa_meta_views.py), [notification_wa_twilio_views.py](notification_wa_twilio_views.py) |
| `/api/v1/admin/makerspace/{makerspace_id}/whatsapp-templates` | 3 | decided in the view, by space, record or role: see [views_templates.py](messaging/views_templates.py) |
| `/api/v1/integrations/makerspace/{makerspace_id}/discord` | 3 | decided in the view, by space, record or role: see [notification_discord_urls.py](notification_discord_urls.py), [notification_slack_views.py](notification_slack_views.py) |
| `/api/v1/integrations/makerspace/{makerspace_id}/mattermost` | 3 | decided in the view, by space, record or role: see [notification_mattermost_urls.py](notification_mattermost_urls.py), [notification_slack_views.py](notification_slack_views.py) |
| `/api/v1/integrations/makerspace/{makerspace_id}/slack` | 3 | decided in the view, by space, record or role: see [notification_slack_views.py](notification_slack_views.py) |
| `/api/v1/integrations/messaging` | 3 | public |
| `/api/v1/admin/makerspace/{makerspace_id}/chat-templates` | 2 | staff with `MANAGE_MAKERSPACE` |
| `/api/v1/admin/makerspace/{makerspace_id}/messaging-settings` | 2 | staff with `MANAGE_MAKERSPACE` |
| `/api/v1/admin/makerspace/{makerspace_id}/reminder-messaging` | 2 | staff with `MANAGE_MAKERSPACE` |
| `/api/v1/admin/platform/spaces/{makerspace_id}/chat-templates` | 2 | superadmin |

21 more routes are in smaller groups. The full list, with request and response shapes, is the OpenAPI schema at
`/schema/`. A permission is named only when every route in the row always asks for it; for the rest, the linked view
decides. "Public" means no sign-in; such a route may still need a signed link, a code or a key.

## Background tasks and schedules

| Scheduled task | When |
| --- | --- |
| `canonical_retention_task` | hourly at minute 35 |
| `disable_dead_destinations_task` | hourly at minute 50 |
| `sweep_messaging_task` | 300.0 |
| `sweep_notification_outbox` | every minute |
| `wipe_messaging_credentials_task` | daily at 02:15 UTC |

Started on demand by the app: `broadcast_batch`, `resume_broadcasts`, `deliver_envelope`, `deliver_email_task`,
`deliver_notification_task`, `deliver_messaging_task`, `deliver_transient_email_task`, `deliver_transient_sms_task`.

How each one behaves is in [background jobs](../../../docs/architecture/background-jobs.md).

## Signals sent and received

Sends none of its own. Receives none.

## Settings, module and capability keys

- Module keys: `telegram`, `email`, `sms`, `whatsapp`, `slack`, `mattermost`, `discord`, `webhook`.
- Switches under those modules: `email.sender_identity`.
- Settings read: `ALLOW_PRIVATE_SMTP_HOSTS`, `CELERY_BROKER_URL`, `CELERY_TASK_ALWAYS_EAGER`, `DEFAULT_FROM_EMAIL`,
`EMAIL_BACKEND`, `EMAIL_HOST`, `EMAIL_HOST_PASSWORD`, `EMAIL_HOST_USER`, `EMAIL_PORT`, `EMAIL_PROVIDER`,
`EMAIL_PROVIDER_CONFIG_FILE`, `EMAIL_PROVIDER_WEBHOOKS_ENABLED`, `EMAIL_SMTP_TIMEOUT`, `EMAIL_TASK_HARD_TIME_LIMIT`,
`EMAIL_TASK_SOFT_TIME_LIMIT`, `EMAIL_USE_SSL` and 25 more; also the shared `AWS_` storage settings. Meanings are in
the [environment reference](../../../docs/environment-reference.md).

## Constants

Some of its limits: `DEFAULT_EMAIL_TASK_HARD_SECONDS` (20), `DEFAULT_EMAIL_TASK_SOFT_SECONDS` (15),
`DEFAULT_GRACE_HOURS` (24), `DEFAULT_SMTP_TIMEOUT_SECONDS` (10), `MAX_ATTEMPTS` (6), `MAX_BODY` (262,144), `MAX_BYTES`
(5,242,880), `MAX_DATE_FORMAT_CHARS` (64), `MAX_DOCUMENT_BYTES` (5,242,880), `MAX_FILTER_CHARS` (2,000,000).

## Calls

`accounts`, `admin_api`, `audit`, `backup`, `bookings`, `core`, `encryption`, `events`, `groupings`,
`hardware_requests`, `machines`, `maintenance`, `makerspaces`, `managed_hosting`, `notifications`, `operations`,
`organizations`, `payments`, `separability`, `space_controls`, `tenant_migration`, `tenant_rls`.

## Called by

`accounts`, `admin_api`, `apiclients`, `backup`, `bookings`, `card_designs`, `devices`, `encryption`,
`event_reimbursements`, `events`, `evidence`, `hardware_requests`, `hosting_requests`, `id_programmes`, `inventory`,
`machines`, `maintenance`, `makerspaces`, `managed_hosting`, `member_answers`, `notifications`, `operations`,
`organizations`, `payments`, `presence`, `shop`, `space_controls`, `tenant_migration`.

## When its module is off

With `telegram`, `email`, `sms`, `whatsapp`, `slack`, `mattermost`, `discord`, `webhook` off for a space, the matching
routes answer 404 with the code `module_disabled` and the screens disappear. Stored rows stay and come back when the
module is switched on again. The app cannot be left out of a deployment (email, chat and notification delivery
infrastructure).

## Tests

`backend/tests/integrations/`.

Run them with `./scripts/dev.sh test --area notifications`.
