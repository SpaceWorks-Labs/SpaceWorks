---
title: Move a space to another server
group: How-to guides
order: 120
summary: Export one space from the old server and import it on a new one, with identities, secrets and evidence intact.
---

# Move a space to another server

Tenant migration moves **one space** between servers. The most common case is a space leaving a hosted platform to run on its own server.

```mermaid
sequenceDiagram
  participant SM as Space Manager
  participant Old as Source server
  participant New as Destination server
  SM->>Old: Backup and restore > Move to your own server
  Old->>Old: Superadmin approves the request
  Old->>Old: Export with the destination key
  Old-->>New: Copy the encrypted file and its SHA-256
  New->>New: Import and activate the space
  SM->>New: Everyone signs in again
```

## Before you start

- A running destination server on the same release or newer. Setup and updates give it a restore key by themselves; its public half is `TENANT_MIGRATION_AGE_RECIPIENT` in its `.env`.
- Superadmin access on both servers.
- A [verified backup](offsite-backups.md) of the source.

## Steps

1. **Request.** The Space Manager opens **Backup & restore > Move to your own server** and asks the platform operator to move the space.
2. **Approve and export.** On the source server the superadmin approves the request (**Platform > Data & recovery > Self-host moves**), opens **personal data access** for the space (the archive holds everyone's data; the export dialog asks for it), and runs the export using the **destination server's** `TENANT_MIGRATION_AGE_RECIPIENT` as the one-shot key. The space is frozen for writes while the move is prepared; clients see HTTP 423 for it. The host form of the export is:

```bash
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py export_portable_tenant_dump --makerspace <slug> --actor-id <superadmin id> \
  --output /var/lib/spaceworks/ops/work/move.tar.age --recipient <destination age public key>
```

The file is then in `/var/lib/spaceworks/ops/work/` on the source server.

3. **Copy.** Move the encrypted archive and its SHA-256 to the destination.
4. **Import** on the destination as its superadmin:

```bash
bash scripts/spaceworks-compose.sh bundled run --rm -v "$PWD/move.tar.age:/move.tar.age:ro" backend --role management \
  python manage.py import_portable_tenant_dump --archive /move.tar.age --sha256 <digest> --actor-id <superadmin id> \
  [--slug <new-slug>] [--decisions decisions.json] [--no-activate]
```

5. **Check.** Open the space and confirm members, loans and evidence. Re-issue kiosk station URLs and PINs.
6. **Retire the source** space only once the move is confirmed.

### If the import stops

The command prints an import number first. If storage or the database does not answer for a while, the import
stays open and this server's scheduler retries it for about five hours. To finish it yourself, or after it was
marked failed, wait 15 minutes and run the same command again with `--retry`:

```bash
bash scripts/spaceworks-compose.sh bundled run --rm -v "$PWD/move.tar.age:/move.tar.age:ro" backend --role management \
  python manage.py import_portable_tenant_dump --archive /move.tar.age --sha256 <digest> \
  --actor-id <superadmin id> --retry <import number>
```

It checks that the archive is the same one, puts its files back, verifies them and activates the space. The
people and records that were already imported are kept, and the source server is never contacted or changed. If
the import stopped before it created the space, the command says so: run it again without `--retry`.

## What travels and what does not

- Every person is created. Staff keep their roles; staff and members keep their password, authenticator and recovery codes. Passkeys only travel when the destination answers on the same domain.
- Sessions and devices never travel, so everyone signs in again.
- If an email already exists on the destination, the import refuses. Pass a `--decisions` file that links that person instead.
- Wallet signing credentials, platform request-rate overrides, the hosting switch and each space's hosting type are platform-level and are re-entered on the target.

> **Warning** A frozen space cannot be changed. If a move is interrupted and its gate expires or is orphaned, a superadmin can reopen the source: **Move a space**, last step, **Reopen**, or on the self-host move's page in `/control/`. Without the console, run `bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py recover_source_migration_gate --makerspace <slug> --actor <username>`. From then on people can change the space again, so every archive made before is out of date. Export again; do not import the earlier file.

## How long the space is paused

The export first pauses changes in the space and waits until every upload address that a browser already holds has ended: about 15 minutes with the standard settings. After that it copies the data. Tell your staff beforehand.

## Between hosted servers

Superadmins can also run and track moves from **Platform > Data & recovery** (the tenant migration pages) and import a space archive under **Import a space**.

Keep the move page open on the source until the switch-over is done: it renews the pause on changes, which otherwise ends after two hours. If the pause ran out or the space was reopened, the page says so and the source refuses to retire: export again and pair again. An archive made with the `export_tenant_migration_archive` command works the same way; one made before this check existed must be exported again.

### If the move did not work out

- **Archive the source only after the new server shows the import as finished and checked.**
- The import failed, expired or is no longer wanted: on the new server choose **Stop the import of (space name) for good**. It signs an abort receipt. Take it to the old server, **Platform > Data & recovery > Moved spaces**, and recover the space there. This also works when the import never created a space.
- The new server is gone for good: on the old server, in **Moved spaces**, choose **Reopen (space name) without a receipt**. You confirm your identity and type the name of the space. Nothing can prove that the other copy is off, so be sure of it first: two live copies cannot be merged.
- The source is only paused, not archived: choose **Reopen**. It works once the pause has run out or its export has finished. Files exported before can no longer be used.

A file handed over by hand (the self-host move above) has no such check, because the two servers never talk. Retire the source only when nobody changed it after the export.

## See also

- [Self-hosting guide: move a space to this server](../self-hosting.md#move-a-space-to-this-server-self-host-move)
- [Backup and restore](../backup-and-restore.md)
