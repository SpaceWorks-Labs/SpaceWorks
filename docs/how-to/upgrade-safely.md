---
title: Upgrade SpaceWorks safely
group: How-to guides
order: 210
summary: Prepare, update with the installer or runner, verify readiness and know what a rollback really means.
---

# Upgrade SpaceWorks safely

An upgrade targets a newer release. `scripts/update.sh --rollback` can restore the previous release and its database snapshot if the activity check passes.

```mermaid
flowchart TD
  A["Read the upgrade guide for the target release"] --> B["Verify a database and object backup, keep .env"]
  B --> C["Pause automatic deploys"]
  C --> D["Run the update"]
  D --> E{"Healthy and ready?"}
  E -- "Yes" --> F["Verify, then resume deploys"]
  E -- "No" --> G["Images roll back by themselves; database stays migrated"]
  G --> H{"Post-update database activity?"}
  H -- "Yes" --> I["Roll forward with a fixed release"]
  H -- "No" --> J["Run --rollback to restore the previous database and release"]
```

## Before you update

1. Read the upgrade guide for your target, for example [Upgrade to 1.0.0](../upgrade-to-1.0.0.md). It lists new migrations and changed behaviour.
2. Verify a current database **and** object-storage backup, and keep a copy of `.env` off the server. The updater's pre-update dump covers the database only, not uploaded files. See [offsite backups](offsite-backups.md).
   A whole-server backup restores only on the exact release that made it, so note the release in `.spaceworks-version` next to your last backup, and make a new backup after the update.
3. Pause automatic deploys (set the GitHub repository variable `SPACEWORKS_DEPLOY` to `false`) and other writers for the maintenance window.
4. If you come from 0.9.x, complete the [fixed-role upgrade](../update-recovery.md#fixed-role-upgrade-2026-10-16) preview first: it is irreversible.
5. If you still run the retired all-in-one image, follow [moving off a single-box install](../update-recovery.md#moving-off-a-single-box-install).

## Update

Pick one:

- **Installer.** Run the one-line installer again and choose **1) Update to this release** (or **3) Both** to update and change areas).
  From 0.9.x this is the only way: the `scripts/update.sh` on a 0.9.x server does not bring the new server files.
- **By hand**, as the install owner, from 1.0.0 onwards:

```bash
bash scripts/update.sh --force
# or an exact published release
bash scripts/update.sh --force --version 1.0.0-main.<run>.<sha>
```

- **Automatic deploys** through a GitHub Actions runner on your server (`bash scripts/install-runner.sh`, then the repository variable `SPACEWORKS_DEPLOY=true`). The runner receives a deploy job after each release and runs `update.sh --force --no-module-changes --version <release>`. It never moves a 0.9.x server to 1.0.0: it skips that server and names the installer.

The updater locks, backs up PostgreSQL to `backups/`, pulls pinned images, runs the migration and orchestration checks, waits for readiness, records `.spaceworks-version` and removes run-once containers.

Useful options: `--no-module-changes` (images only), `--modules-only`, `--all-modules`, `--makerspace <slug>`.

## Verify

- `GET /api/v1/health/readiness/` reports ready.
- Sign in as a superadmin and check **Platform** (backups, offsite copies and scheduler green).
- Spot-check a loan, an event and a payment receipt.

## If something goes wrong

- **A failed update** restarts the previous application images by itself. Forward migrations stay applied, and the pre-update dump stays in `backups/`.
- **To restore the previous release**, run `bash scripts/update.sh --rollback` or choose option **8** in the installer. If the activity check refuses, roll forward with a fixed release. Use a matching object-storage backup to recover uploaded files. See [Database recovery after an update](../update-recovery.md).

> **Warning** `--force` does not override the downgrade refusal. It fails with `Refusing release downgrade` before touching anything.

## See also

- [Install and update](../install-and-update.md)
- [Changelog](../changelog/index.md)
