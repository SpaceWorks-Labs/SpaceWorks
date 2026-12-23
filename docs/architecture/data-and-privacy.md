---
title: Data and privacy
group: Architecture
order: 50
summary: How evidence, the audit log, personal data, exports, backups and migration are handled.
---
# Data and privacy

## Evidence photos

Photos prove handovers and returns. They live in a **private** object-store bucket and are never public. Reads use short-lived signed URLs.

- **Upload.** Browsers upload to a presigned URL that always points at a *staging* key, with the content type and size range bound in the signature. The final key is never client-writable. The workflow promotes the photo exactly once when it is attached.
- **Immutability.** An attached evidence row is never deleted or replaced. The only update is a one-way mark that a workflow has consumed the upload.
- **Retention.** Photo bytes can expire after a configured window (365 days by default). Only the stored bytes are removed; the row, remarks, QR scans and audit history remain, so the accountability trail survives. An expired photo answers "gone" rather than looking for the file.
- **Abandoned uploads.** A separate cleanup, off by default and requiring both a deployment switch and a per-space opt-in, can delete old uploads that were never attached to anything. It keeps a permanent receipt of each deletion.
- **Upload scanning.** An optional antivirus scan policy can be configured for uploads.

## The audit log

Every state-changing action records an entry through one service. The log is **append-only**: the model refuses edits and deletes and PostgreSQL triggers enforce the same rule underneath. Entries are scoped to a makerspace. Metadata is reviewed so entries do not carry secrets. See the [audit action reference](../audit-action-reference.md) and [logging and audit](../logging-and-audit.md).

## What the public can see

Public inventory never exposes storage locations, box IDs, QR codes, scan history, evidence photos, requester history or hidden counts. Each item chooses whether it is public and how availability is shown: exact count, status only (Available, Limited, Unavailable) or hidden. An exact count is shown only if the item also allows it.

## What we collect and why

The shipped privacy page (`apps/operations/legal_defaults.py`) says the same in plain words. Change both together.

| What | Why | Who can see it | How long |
|---|---|---|---|
| Name, e-mail, phone | To sign in, to reach the person, to know who holds what | Staff of a space they deal with, by role. The operator after opening a recorded access window | Until the account is deleted, then 90 days (configurable) |
| Profile: picture, headline, skills, projects, public events attended | So members can find each other | Signed-in people on the installation, unless the person turns it off | Until removed or the account is deleted |
| Requests, loans, bookings, registrations, machine jobs | To run the space | Staff of that space | Contacts and free text go when the account is deleted; the rows stay |
| Handover evidence: scans, remarks, photos | To prove who had an item and in what state | Staff allowed to handle evidence | Photo files 365 days by default; the record stays |
| Check-ins | Safety, opening the door, counting visits | The space's screen and its public "now" page show names, unless the space or the person hides them | With the membership's records |
| Payments, tax details, receipts | Accounts and tax law | Staff who handle money | Kept, also after an account is deleted |
| A minor's birth date, a guardian's contacts and signed consent | To know when a guardian must agree | Staff who manage members | Birth date and contacts go with the account; the signed consent stays as proof |
| Device and network fingerprints | To notice unusual sign-ins | The person; never as raw addresses | Devices 180 days, networks 90 days after last use |
| Statistics, session replay, error reports from outside services | To see what is used and what breaks | The chosen provider and the operator | Off unless the operator sets it up **and** the visitor agrees to that purpose |
| CAPTCHA and leaked-password check, when on | To stop bots and stolen passwords | Cloudflare sees the address and browser; Have I Been Pwned gets five characters of a hash | Not kept by Space Works |

## Personal data

- **Scoped encryption.** Selected personal fields (such as phone and email in some flows) can be encrypted per space with keys held outside the database, plus a keyed index so search still works. It is opt-in and must be enabled deliberately; read the [operator runbook](../scoped-pii-encryption.md) before turning it on, because switching it off is not a rollback.
- **Key rotation.** Per-space keys can be rotated, including an emergency re-key.
- **Sign-in memory.** To spot unusual sign-ins the app stores keyed fingerprints of devices and networks, not raw addresses, and forgets them on a schedule.
- **Account deletion.** A member can delete their account after settling obligations. Sessions end immediately, memberships are revoked, and identity copies are archived for 90 days (configurable) before a daily purge removes them. See [account deletion](../privacy-account-deletion.md) and [account portability](../account-portability.md).
- **Analytics access.** BI tools get read-only logins over curated views, scoped to a space. See [integrations](integrations.md).

## Inventory import retention

Inventory import jobs retain uploaded files, parsed rows, column mappings, and detailed results for 30 days after completion or failure. A daily cleanup deletes that material and keeps the job status, timestamps, and counts.

When an account is erased, the purge removes the uploaded files and parsed rows of every import job that account started at once (the stored file first, then the reference), keeping status, counts and outcome. Text about other people inside inventory rows of jobs started by someone else is removed by the 30-day cleanup above. Member imports run immediately and keep no job.

## Money records

Money owed is recorded in a permanent ledger that does not depend on the online payment rail. Receipts and manual settlements are append-only, with corrections recorded as new rows. A restricted member can still see and pay their own charges.

## Exports, backups and moving spaces

```mermaid
flowchart LR
  Live[("Live database and object files")] --> Whole["Whole-deployment archive<br/>nightly, sealed to the platform key"]
  Live --> Space["One-space archive<br/>nightly or on demand"]
  Live --> Dump["Pre-update dump"]
  Live --> Export["Data export<br/>for a person or a space"]
  Space --> Mig["Tenant migration<br/>move a space to another deployment"]
  Whole --> Off["Offsite copy<br/>your own S3 bucket"]
  Space --> Off
```

- **Backups.** The whole deployment is archived nightly and encrypted to the platform key; each space is archived on its own schedule and can be restored from the app. Every update also takes a pre-update database dump. Offsite copies go to an S3-compatible bucket you own and are read back and checked. Restoring one space never rolls back accounts, the audit history, money records or evidence photos. See [backup and restore](../backup-and-restore.md).
- **Data export and tenant migration.** Every data model is classified so exports and moves know what to include, what to strip (such as credentials and provider handles) and what must stay. A space can be moved to another deployment, including from a hosted deployment to its own server. A frozen source gate prevents divergence during the move.
- **Retention and purge.** A superadmin can archive or purge a space; purge is a deliberate, separately confirmed act, and shared organizations are never purged with a space.
