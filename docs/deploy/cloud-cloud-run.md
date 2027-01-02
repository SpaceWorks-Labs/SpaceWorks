# Google Cloud Run

Read [hosting contracts](cloud-overview.md), [environment/setup](cloud-environment.md) and
[recovery](cloud-recovery.md). Recipe inputs: `deploy/cloud-run/`. Use the full service/Jobs artifacts or the separate free directory. Billing/card and account allowances require verification. Free concurrency is one; post-response background work is forbidden.

1. Provision PostgreSQL 16/17 direct/session transport, required extensions and a narrow runtime login.
   Provision independent private/public-final object buckets, actual capability facts and a verified email sender.
2. Render protected configuration with the wizard. Every role, full or free, uses the same immutable
   spaceworks-backend digest; the profile is chosen at start-up by SPACEWORKS_DEPLOYMENT_MODE/PROFILE.
   Replace example zero digests only with qualified builds.
3. Run the fixed release role with finite maintenance credentials before traffic. Verify DB identity, app-only
   grants, recovery state, migrations, encryption and real native storage proofs. Residents get runtime credentials only.
4. Full Redis needs web/worker/one elected beat. Full brokerless needs web/worker/scheduler <=60 seconds.
   Optional SSE uses a separate live process; otherwise use polling. [Free](cloud-free.md) has its own topology.
5. Configure exact origins, ingress, proxy count, health checks and restart policy. Verify actual mail receipt,
   uploads/privacy, domain workflows, task progress and recovery refusals. YAML rendering alone is insufficient.
6. Upgrade through the provider using an immutable build. Stop web, worker, beat and live before the release job and start them afterwards ([why](cloud-environment.md)). Image rollback leaves forward migrations applied.
   Before uninstall, stop jobs/services and delete only explicitly named/tagged resources; retain required custody,
   finance/deletion records, escrow and independent recovery artifacts.

Recovery record for this installation: database plan/backups/PITR = UNVERIFIED; object retention/recovery =
UNVERIFIED; offline rebuild and same-artifact portable dump drill = NOT RUN. Follow [the runbook](cloud-recovery.md)
into a new non-routable deployment and attach DB/object/decryption evidence. Ordinary archives cannot be restored.
Signup, provider schema/CLI validation and live acceptance remain required; this guide claims no price or SLA.
[Provider reference](https://docs.cloud.google.com/run/docs/deploying) reviewed 2026-10-18; recheck before provisioning.

## Request size

Cloud Run itself accepts larger bodies than SpaceWorks takes. The app refuses any request over 10 MiB, so
leave that to the app; a load balancer or API gateway in front may be set to the same 10 MiB. Uploads of
larger files go straight to object storage through presigned URLs.

## New in 1.0.0

See [the 1.0.0 settings](cloud-environment.md#new-settings-in-100) and [choose your hosting](../choose-your-hosting.md). The rendered service YAML now carries every non-secret 1.0.0 setting at its default; mount `TURNSTILE_SECRET_KEY` and `WEB_PUSH_VAPID_PRIVATE_KEY` from Secret Manager only when you turn those features on. Brokerless Cloud Run uses the external scheduler, which runs every beat entry from the catalogue.
