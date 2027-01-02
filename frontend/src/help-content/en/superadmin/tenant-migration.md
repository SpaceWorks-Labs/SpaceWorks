---
title: Move a space to another server
summary: Move a space between two Space Works servers, or hand it over to its own self-hosted server.
order: 90
keywords: tenant migration, move space, transfer, self-host, export, import, cut over, fingerprint, disclosure
---
## Between two servers you run

Open **Move a space** on both servers and work through the steps in order:

1. **Review disclosure** (source): approve exactly whose personal details travel.
2. **Pin deployments**: compare fingerprints with the other operator outside the app.
3. **Encrypt export** (source). The archive holds everyone's personal data, so open **personal data access** for the space first (top of the page).
4. **Import & resolve** (target): decide each person: link to an existing account, keep as a walk-in, or withhold.
5. **Verify & materialise** (target).
6. **Cut over**: the source stops taking changes and the target goes live.

![Screenshot: the Move a space steps](screenshot:sa-tenant-migration)

Keep the page open on the source until the switch-over is done. It keeps the pause on changes alive, and tells you if the pause ran out or the space was reopened. Then export again and pair again: an older archive can no longer switch over.

It's one-way. The source space is archived, not deleted, and only one server is writable at a time. Staff sign-ins travel with the space.

### If it does not work out

- The import failed or is not wanted any more: on the new server choose **Stop the import of** *(space name)* **for good** and take the abort receipt to the old server, **Data & recovery**, **Moved spaces**. If the import is no longer listed there, choose **Sign the abort receipt**. After that, the archive can never go live on the new server: to move the space later, export it again.
- The new server is gone for good: in **Moved spaces** choose **Reopen** *(space name)* **without a receipt**. Be sure the other copy is off, because two live copies cannot be merged. If the lost server comes back, keep it closed to everyone but you. If the copy is not active yet, stop its import for good. If it is already active, archive it there; no receipt is needed.
- The space is only paused: choose **Reopen** in the last step, once the pause has run out or its export has finished. Files exported before can no longer be used.

## A space moving to its own server

A Space Manager asks from **Backup & restore**, **Move to your own server**.

1. In **Platform > Data & recovery > Self-host moves**, choose **Approve…** beside the request (or **Decline…**).
2. Choose **Export…**, open **personal data access** if you are asked to, paste the new server's encryption key and choose **Start export**.
3. Download the encrypted file and give it, with its checksum, to the new server's operator.
4. Delete the file from this server, and archive the space once the move is confirmed. If the space stays here after all, open **Move a space**, last step, and choose **Reopen**.

If the import stops on the new server, its operator runs the same command again with `--retry` and the import number. That never changes the old server. If the space was reopened after the export, make a new export first.

Personal data access lasts 30 minutes. If it closes before the export begins, the move is marked failed, the space keeps working, and you can open it and export again.

Every step needs you to confirm your identity again. Nobody can change the space while the export runs: about 15 minutes, plus the time to copy the data.

> **Who can do this:** the platform superadmin on each server.
