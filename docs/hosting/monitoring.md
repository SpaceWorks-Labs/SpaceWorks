---
title: Monitoring
group: Hosting
order: 120
summary: Health endpoints, the Platform dashboard and problem checks, Prometheus metrics and the Grafana and Metabase analytics options.
---

# Monitoring

## Health endpoints

Two unauthenticated endpoints on the backend:

| Endpoint | Meaning |
| --- | --- |
| `GET /api/v1/health/` | The process is up. Returns `{"status": "ok"}`. It answers 503 while the recovery gate is closed (database unreachable, or a restore is running). |
| `GET /api/v1/health/readiness/` | The app is ready to serve: use it after an update or restore. |

The Compose files already use these for container health checks and for the updater's readiness wait.

## Platform dashboard and problem checks

Active superadmins have a **Platform dashboard** in the staff console with platform counts, per-space usage,
delivery counts and backup, offsite-copy, scheduler and update state. It runs an explicit list of problem
checks on demand, each returning `ok`, `warn` or `error` with a plain message and a link to fix it. Examples:
a backup older than one and a half times the backup interval warns and older than three times errors (36 and 72 hours with a daily schedule); a failed or abandoned offsite copy
errors; a scheduler that has not run recently warns. Space Managers have a **Usage and limits** tab for their
own space. See [Own and hosted spaces](managed-spaces.md#who-sees-usage).

## Metrics

`GET /api/v1/metrics/` serves Prometheus metrics. It is hidden (404) until you set `METRICS_TOKEN`; pass it as
`Authorization: Bearer <token>`, never in a query string. Keep `/api/v1/metrics*` unreachable from the public
internet.

Set `ROUTE_METRICS_ENABLED=true` to add request counters and latency histograms by route template, method
and status. Labels never contain raw URLs, query strings, user IDs or tokens. The standard Compose files and the
Helm chart configure the multi-process directory automatically. Persist and retain the metrics in your own
Prometheus; Space Works stores no request history. Scrape each backend and live process individually rather
than through a load balancer. The details are in [Monitoring and private web analytics](../monitoring-and-analytics.md).

Optional error tracking: set `SENTRY_DSN`. The SDK loads only when set, and personal data is never sent.

## Logs

Logs are one JSON object per line outside development, each carrying the request's `X-Request-ID`. On an
installed server:

```bash
scripts/spaceworks-compose.sh bundled logs backend
```

The installer's own log is `install.log` in the install directory. Business events are in the audit log; see
[Logging and audit](../logging-and-audit.md).

## Analytics with Grafana or Metabase

Space Works does not bundle Grafana or Metabase. With the `analytics` module on (it is off by default), each
space gets a **read-only database login** limited to curated views, and the platform gets its own login. Point
either tool at them, or both:

- [Grafana setup](../grafana-setup.md), including a ready-made data source and starter dashboards.
- [Metabase setup](../metabase-setup.md), including embedding dashboards in the staff console.
- [Analytics views](../analytics-views.md), the list of views and what they expose.

## Scheduled jobs

The bundled Celery beat runs scheduled jobs, including return reminders and backups. The Platform dashboard's
scheduler check warns if it stops. See [Backups and restore](backups.md#verify-a-backup) for the drills.

## Outbound messages: worker health and queue backlog

Email, SMS, push, chat and webhook notifications are sent by the Celery worker. If the worker stops, requests keep working but nothing is delivered and the backlog grows (it is kept, and sends when the worker returns; sealed one-time codes expire after 15 minutes).

- **Worker health.** The Platform dashboard shows the last worker heartbeat (each mail task records one). A stale heartbeat with a growing backlog means the worker is down: `bash scripts/spaceworks-compose.sh bundled ps worker` and `bash scripts/spaceworks-compose.sh bundled logs worker`.
- **Backlog.** The **Platform dashboard** shows the delivery totals. For single messages, [open the control panel](../self-hosting.md#reaching-the-control-plane) (it is off by default) and look at Email logs (status `pending`/`failed`) and Notification envelopes (`processed at` empty). Redis queue depth: `bash scripts/spaceworks-compose.sh bundled exec redis redis-cli llen celery`.
- **Stuck jobs.** Fan-out jobs that failed six times are marked dead and log `fanout_job_dead`; one-time-code mail logs `transient_email_failed` for each failed attempt, `transient_email_gave_up` when no attempt is left and `transient_email_payload_expired` when the code expired first. See [Alerts and what to do](#alerts-and-what-to-do).
- **Brokerless and free installs** have no separate worker; messages are sent inline by the web container and the scheduler tick drains retries.

## Alerts and what to do

Without any monitoring tool you are still told when backups or scheduled jobs stop: the web server shows superadmins a warning in the console and mails them once a day, if outgoing mail is set up ([Backups and restore](backups.md)). The console warning does not need mail. It cannot do that when the web server itself is down, so point an outside monitor at the readiness address.

The Platform dashboard runs the problem checks named in the last column. With Prometheus, alert on these metrics:

| Metric and condition | What it means | What to do | Check |
| --- | --- | --- | --- |
| `up` is 0 for 5 minutes (Prometheus's own series for the scrape) | The backend does not answer the scrape, so none of the metrics below arrive. | Check that the backend is running, its logs and the scrape's `METRICS_TOKEN`. | none |
| `spaceworks_celery_broker_up` is 0 | Redis does not answer. Nothing is queued or delivered. | `bash scripts/spaceworks-compose.sh bundled ps redis`, then the Redis logs. | none |
| `spaceworks_worker_up` is 0 for 5 minutes | No worker heartbeat. Messages wait in the queue. | `bash scripts/spaceworks-compose.sh bundled ps worker` and `bash scripts/spaceworks-compose.sh bundled logs worker`; restart it. | `email` |
| `spaceworks_worker_heartbeat_age_seconds` keeps rising | The same, with how long it has been. | As above. | `email` |
| `spaceworks_celery_queue_length` keeps growing for 10 minutes | The worker is down or slower than the work arriving. | Check the worker, then the outbound providers. | `email` |
| `spaceworks_scheduled_task_failing` is 1 | The latest run of that task failed. | Search the logs for `scheduled_task_failed` or the task name. | `scheduler` |
| `time() - spaceworks_scheduled_task_last_run_timestamp_seconds` above three times `spaceworks_scheduled_task_interval_seconds` for 15 minutes (a task never run counts from when it was first scheduled) | Beat or the cron entry stopped. | Check the beat container or the host's scheduler. | `scheduler` |
| `spaceworks_backup_failed` is 1 | The latest deployment backup failed. | Read the error on the Platform dashboard, then [verify a backup](backups.md#verify-a-backup). | `backup` |
| `spaceworks_backup_automatic_enabled` is 1 and `spaceworks_backup_last_success_timestamp_seconds` is older than 36 hours on a daily schedule (0 when there has never been one) | The backup is overdue. Managed hosting exports no backup series: the provider takes them. | Check the scheduler and storage, then run a backup. | `backup` |
| Readiness answers 503 | The database, migrations, restore marker or encryption keys are not usable. | Search the backend logs for `readiness_unavailable` (`error_class` and `reason`); signed-in staff also see the `detail` field. With the database unreachable, or during a restore, the request is refused before this check and no such line is written: look at the database and the restore first. | none |

Alert on these log events:

| Log event | What it means | What to do |
| --- | --- | --- |
| `readiness_unavailable` | The app stopped being ready to serve. Written once, when the state or its reason changes. | `reason` names what is not usable: the database, migrations, the restore marker or the encryption keys. |
| `operator_alert_send_failed` | The e-mail about overdue backups or stopped jobs was not accepted. It is tried again in an hour. | Check the mail settings; the console warning still shows. |
| `operator_alert_check_failed` | The web server could not check backups and scheduled jobs, or could not prepare the e-mail. | `error_class` says why; check the database and the mail settings. |
| `scheduled_task_failed` | A task under `run_scheduled_tasks` raised. `error_type` and `trace` say where. | Fix the cause; the next pass runs it again. |
| `transient_email_gave_up` | A one-time message by email will not be sent. | Check the mail settings; the person has to ask for a new code. |
| `transient_sms_gave_up` | A one-time message by text will not be sent. | Check the SMS provider settings. |
| `transient_email_payload_expired` | The worker reached the message after its code expired. | Check the worker and the queue length. |
| `fanout_job_dead` | A notification job failed six times and stopped. | Use `fn` and `error_class` to find the cause. |
| `metrics_broker_unreachable` | The metrics scrape could not reach Redis. | As for `spaceworks_celery_broker_up`. |
| `worker_heartbeat_write_failed` | The worker could not record its heartbeat in the cache. | Check Redis. |
| `payment_checkout_creation_failed` | A payment page could not be opened. | Check the payment provider settings for the space. |
| `payment_bill_recovery_failed` | A charge could not be recorded again by the sweeper. | Search the logs around it; the sweeper retries. |
| `evidence_storage_unavailable` | Photo storage did not answer. | Check the object storage service and its credentials. |
