# Scoped PII encryption operator runbook

> **Opt-in only.** Both self-hosted and managed deployments remain OFF until an
> operator explicitly sets `PII_ENCRYPTION_ENABLED=True`. Managed PostgreSQL or
> storage does not opt a deployment in. Turning this flag off after rollout is
> **not** a rollback: ciphertext will no longer be readable by the application.
> Run the fenced `decrypt_scoped_pii` rollback below before disabling it.

This runbook is for an operator with Django management-command access, a
protected secret store, database backup/restore access, and an active
superuser ID (`$ACTOR_ID`). Do not put keys in shell history, tickets, logs, or
command output. Use a secure secret manager in production; the root-owned
files below are an example protected sink for a self-hosted host.

## Turn it on for a server that already runs

> **Decide first: this may not be undone.** As soon as one of these records is encrypted, by the backfill or because
> somebody makes a new one, encryption **cannot be switched off on this server any more**:
>
> - machine usage (`machines.MachineUsageEntry`)
> - event feedback (`events.EventFeedbackResponse`)
> - attendance certificates (`events.EventAttendanceCertificate`)
> - confirmed or sent event messages made with the composer (`events.EventBroadcast`)
>
> They are history that nothing may change, and nothing turns them back into plain text. Work goes on as normal, but
> the server needs its keys for good: without them this text is lost. Only the backup of step 2 brings back a server
> without encryption, and everything done since then is missing in it.
>
> Birth dates used as proof of age and the protected payment details (payees, payout decisions, prize claims, tax
> details of donors) are encrypted on every server and stay so in any case.

Do these in this order. Each step is described in the sections below.

1. **Keys.** [Configure secrets and a broker](#configure-secrets-and-a-broker), and keep a copy of both keys off the
   server.
2. **Backup.** Run `bash scripts/backup-now.sh` before you change anything. Step 3 removes text from the platform mail
   log that cannot be brought back.
3. **Switch.** [Close the write fence and stop the app](#fence-operations-and-platform-log-redaction), bind the search
   key, redact the platform mail log, set `PII_ENCRYPTION_ENABLED=True` and run `bash scripts/apply-settings.sh`. Leave
   the fence **closed**: some records can only be encrypted while it is.
4. **Backfill.** Encrypt what is already stored, for every space and every model. `$OPERATION` is the number that closing
   the fence printed. For one space:

   ```sh
   for label in $(bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py shell -v 0 -c "from apps.encryption.registry import registered_labels; print(*sorted(registered_labels()))"); do
     bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py backfill_scoped_pii --makerspace "$MAKERSPACE_ID" --model "$label" --fence-operation "$OPERATION" || echo "look at $label"
   done
   ```

   Money records that are always encrypted answer with `Use --verify-only`. That is expected. If a run stops, run it
   again: what is done stays done. On a big server you may open the fence earlier, after the
   [records that need it closed](#records-that-need-the-closed-fence) are done for every space, and run the rest
   without `--fence-operation` while people work.
5. **Open.** [Open the fence](#fence-operations-and-platform-log-redaction). People can work again.
6. **Check.** Run the same loop with `--verify-only` in place of `--fence-operation "$OPERATION"`; it covers every model. Then
   run `reindex_scoped_pii ... --verify-only` for the four models it takes: `hardware_requests.HardwareRequest`,
   `events.EventRegistration`, `machines.MachineServiceRequest` and `machines.MachineUsageEntry`. The
   [rollout sequence](#dual-read-rollout-sequence) lists everything to check.

The way back is the [fenced decrypt rollback](#fenced-decrypt-rollback-and-schema-reversal), as long as none of the
records named at the top is encrypted. It does not undo the
mail log redaction, and records that are always encrypted stay encrypted.

## Configure secrets and a broker

A server that setup installed already has `PII_MASTER_KEY` and
`PII_SEARCH_HASH_KEY` in `.env`. Keep those and skip the commands below.

Create independent 32-byte Fernet master and HMAC search secrets without
printing them. The command text contains no secret and writes files readable
only by root; replace this sink with your Vault/KMS/secret-manager write API
where available.

```sh
sudo install -d -m 0700 /etc/inventory-manager/secrets
sudo sh -c "umask 077; openssl rand -base64 32 | tr '+/' '-_' > /etc/inventory-manager/secrets/pii_master_key"
sudo sh -c "umask 077; openssl rand -base64 32 | tr '+/' '-_' > /etc/inventory-manager/secrets/pii_search_hash_key"
```

Back up both secrets in the restricted operator vault before enabling the
feature. Losing the master/KEK makes data unreadable; losing the search key
makes search indexes unrebuildable. Never reuse either value for
`API_CLIENT_ENC_KEY` or another application secret.

Self-hosted local wrapping uses the following environment (load values from the
secret sink, rather than exporting literal values in an interactive shell):

```dotenv
PII_ENCRYPTION_ENABLED=False
PII_ENCRYPTION_DUAL_READ=True
PII_KEY_BROKER=local
PII_MASTER_KEY=<contents of protected pii_master_key>
PII_MASTER_KEY_PREVIOUS=
PII_SEARCH_HASH_KEY=<contents of protected pii_search_hash_key>
PII_DEK_CACHE_TTL_SECONDS=300
```

Managed or self-hosted AWS KMS wrapping remains opt-in too. boto3 ships in
`backend/requirements.txt`, so no extra install is needed. Give the process identity
KMS encrypt/decrypt access, and use a KMS alias where possible:

```dotenv
PII_ENCRYPTION_ENABLED=False
PII_ENCRYPTION_DUAL_READ=True
PII_KEY_BROKER=aws_kms
PII_AWS_KMS_KEY_ID=alias/inventory-manager-pii
PII_AWS_KMS_REGION=ap-south-1
PII_AWS_KMS_ENDPOINT_URL=
PII_SEARCH_HASH_KEY=<contents of protected pii_search_hash_key>
```

`PII_AWS_KMS_REGION` and `PII_AWS_KMS_ENDPOINT_URL` are optional (the latter is
normally only for an approved KMS-compatible endpoint). With an alias, set the region: the same alias in another region is
another key. `PII_MASTER_KEY` and
`PII_MASTER_KEY_PREVIOUS` are unused by the KMS broker. Write these settings into the settings file: a value that is only
in the shell or in a service file [stops setup and updates](update-recovery.md#a-setting-that-only-the-app-has). Do not enable a mixed
old/new fleet.

## Preflight and initial binding

With the feature still disabled, deploy all code and run ordinary health/check
validation. Create or verify the active DEK for each makerspace only with the
future enabled configuration available to the command process; unwrap every
retained DEK version as part of the enabled readiness preflight. Startup and
readiness fail closed when a broker, wrapped DEK, active search generation, or
search-key fingerprint is unavailable or mismatched.

Run every command on this page on the server, from the install folder. Set the
variables the commands use first, for example `ACTOR_ID=1`. The numbers of the
superadmins come from the command in
[Rotate encryption and secret keys](how-to/rotate-keys.md#the-key-encryption-key-pii_master_key).
After you change `.env`, run `bash scripts/apply-settings.sh`.

During the fenced enable-transition window described below, bind generation 1:

```sh
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py bind_pii_search_key --initial --actor-id "$ACTOR_ID"
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py check
```

The command also looks for typed text that starts like an encrypted value and names
a key the space already has. It puts one space in front, because after this point
such text could not be told from a damaged value. It prints every place it could not
change (an append-only record). A value that opens with its key is never touched.

The command is idempotent only for the same fingerprint and sole active
generation. Treat any mismatch as an incident: keep the fence closed, restore
the intended secret, and rerun readiness. Exercise an all-DEK preflight on a
restored copy before production: enable the intended broker settings and run
the application readiness/health probe so each existing key version is
unwrapped, without displaying key material.

## Fence operations and platform log redaction

All maintenance writes require a persistent fence operation. Stop intake and
drain workers first. Capture the UUID printed by the close command as
`$OPERATION`; it is also the resume token after a crash. The supported kinds
are `enable_transition`, `decrypt_rollback`, and `search_rotation`.

```sh
# Global enable, rollback, or search-key maintenance (closes the platform and every tenant)
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py close_pii_write_fence --all-makerspaces \
  --operation-kind enable_transition --actor-id "$ACTOR_ID"

# A makerspace-only maintenance operation
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py close_pii_write_fence --makerspace "$MAKERSPACE_ID" \
  --operation-kind decrypt_rollback --actor-id "$ACTOR_ID"

# Reopen only after the operation's verification gate has passed
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py open_pii_write_fence --operation "$OPERATION" --actor-id "$ACTOR_ID"
```

For the initial transition, while the global `enable_transition` fence is
closed and the old fleet is stopped, inspect then irreversibly redact platform
mail logs:

```sh
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py redact_platform_email_logs --dry-run --actor-id "$ACTOR_ID" \
  --fence-operation "$OPERATION"
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py redact_platform_email_logs --apply --actor-id "$ACTOR_ID" \
  --fence-operation "$OPERATION"
```

This command is enabled-transition-only; redacted platform recipient/body data
cannot be recovered, including by decrypt rollback. A failed process restart
leaves the persisted fence closed: correct the cause, resume the same operation
and command checkpoint, validate, then reopen. Do not bypass the fence with ORM
or SQL writes.

### Records that need the closed fence

These are history that nothing may change. The backfill may encrypt them only while the `enable_transition` fence is
closed and with `--fence-operation "$OPERATION"`:

- `inventory.EquipmentProposalReceipt`, `inventory.EquipmentConsumableUseReceipt`, `integrations.MessagingConsent`,
  `makerspaces.GuardianConsent`, `devices.PrinterJob`
- `events.SubmissionSnapshot`, `events.HackathonApplicationAnswerRevision`, `events.ApplicationReview`,
  `events.TeamComment`, `events.EventContributionHoursEntry`, `events.EventShiftAttendanceCorrection`,
  `events.EventHelpAction`, `events.EventHelpComment`, `events.MentorRoundCheckin`, `events.OfficeHoursChange`,
  `events.EventRoleAnswerRevision`, `events.EventRequirementOverride`, `events.JudgingReason`, `events.JudgeScore`,
  `events.JudgePairwiseComparison`, `events.StageFormResponseRevision`
- `event_reimbursements.ClaimAppeal`, `event_reimbursements.ClaimAttendanceAttestation`, `event_reimbursements.ClaimDecision`,
  `event_reimbursements.ClaimLine`, `event_reimbursements.ClaimLineDecision`,
  `event_reimbursements.ClaimScreeningReview`, `payments.EventPayeeReview`, `payments.PayoutHold`,
  `payments.ReceiptAllocationOverride`

Was the fence opened too early? Close it again with `--operation-kind enable_transition`, run the backfill for these
records, and open it. Every other record, including machine usage, event feedback, certificates, sent event messages,
booking departures and application reviews by stage, can be encrypted with the fence open or closed.

## Dual-read rollout sequence

1. Deploy H1-H4 everywhere with `PII_ENCRYPTION_ENABLED=False` and `PII_ENCRYPTION_DUAL_READ=True`; verify byte-for-byte legacy source storage and new platform EmailLog persistence/field-value behavior, compatible report/public-policy outputs, the documented search/sort/`__str__` changes, open fence rows, green tests, and zero pre-existing envelope markers. Mutating backfill/reindex commands must refuse to run in this state.
2. Generate independent `PII_MASTER_KEY` and `PII_SEARCH_HASH_KEY` secrets (or provision KMS and install the optional dependency). Back them up in the operator secret store; losing either makes data unreadable or search unrebuildable.
3. Run non-mutating wrapping/search preflight and create/verify one active DEK per makerspace; unwrap every existing DEK version. Do not redact platform logs or bind a search key while normal flag-off writers are running.
4. Enter a brief maintenance/drain window: stop intake, drain jobs, close the global write fence (which waits for in-flight mapped writers), and stop every flag-off web, worker, scheduler, and long-running command process. While the fence remains closed, run `bind_pii_search_key --initial`, then `redact_platform_email_logs --dry-run` and `--apply`; verify generation 1's fingerprint matches the configured key and every existing platform row has empty recipient/text/HTML plus a fixed non-PII subject/event label. Keep `PII_ENCRYPTION_DUAL_READ=True`, set `PII_ENCRYPTION_ENABLED=True`, start the replacement fleet, and require readiness from every process against the persisted search generation and every DEK version. Once the enabled fleet is exclusively ready, and before the fence opens, run `backfill_scoped_pii` with `--fence-operation` for the [records that need the closed fence](#records-that-need-the-closed-fence) in every makerspace. Only then may the operator reopen the global fence and restore traffic/jobs. This single fleet switch activates authenticated envelope reads, legacy plaintext reads, encryption-on-write, generation-bound Bloom/exact-index-on-write, enabled platform-log minimization, and indexed lookup. A rolling mixed-flag restart is forbidden because an old process could read a new envelope as plaintext. Do not start backfill until the enabled fleet is exclusively active.
5. Before mutation, record database size, free disk/WAL headroom, replica lag, and autovacuum health; require capacity for the measured rewrite/WAL amplification plus a fresh encrypted backup. Benchmark a conservative batch size on a restored production-like database for both self-hosted PostgreSQL and the managed transaction-pooler profile, and start production at or below the tested managed-platform size. Run `backfill_scoped_pii` and then the H3-revised `reindex_scoped_pii` for every remaining makerspace/model in throttled, bounded row-locked batches. Pause on disk/WAL/lag thresholds, avoid long transactions, and schedule/observe post-rewrite `VACUUM (ANALYZE)` rather than assuming space is immediately reclaimed. Concurrent normal writes remain encrypted/indexed and serialize with each command's lock. Rerun both commands idempotently to close interrupted batches, then verify counts and sample authorized reads without printing PII.
6. Run strict verify-only plus the expanded leak sweep. Confirm zero nonempty plaintext mapped values, zero missing/stale/wrong-generation Bloom/exact/event hashes, the configured key fingerprint matches the sole active generation, no plaintext makerspace EmailLog/Notification/audit/log copies, no unredacted enabled-mode platform logs, no corrupt envelopes, one active DEK per makerspace, no mapped-field DB expressions, and unchanged report totals/API shapes.
7. Optionally set `PII_ENCRYPTION_DUAL_READ=False` and restart all processes. This is the desired steady state. Keep it true only for a time-boxed compatibility window.

For each makerspace/model, use a measured, conservative batch and record each
printed `checkpoint` before continuing. These commands have `--batch-size` and
`--resume-after-pk`, not built-in WAL/disk/lag thresholds; monitor those outside
the command and pause before the agreed thresholds. Use `--dry-run` and
`--verify-only` first, keep transactions bounded, and schedule `VACUUM (ANALYZE)`
after the rewrite.

```sh
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py backfill_scoped_pii --makerspace "$MAKERSPACE_ID" \
  --model hardware_requests.HardwareRequest --batch-size 100 --resume-after-pk 0
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py reindex_scoped_pii --makerspace "$MAKERSPACE_ID" \
  --model hardware_requests.HardwareRequest --batch-size 100 --resume-after-pk 0
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py reindex_scoped_pii --makerspace "$MAKERSPACE_ID" \
  --model hardware_requests.HardwareRequest --verify-only
```

## Fenced decrypt rollback and schema reversal

First check that there is a way back. Nothing is changed by this:

```sh
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py decrypt_scoped_pii --makerspace "$MAKERSPACE_ID" \
  --model hardware_requests.HardwareRequest --dry-run --actor-id "$ACTOR_ID"
```

If it says `These records stay encrypted for good`, stop here and keep encryption on. It looks at every space of the
server. The real run refuses for the same reason before it changes the first record, so nothing is left half decrypted.

Rollback is global. Keep the global and every makerspace fence closed from the
first decrypt batch through proof, fleet replacement, and disabled-mode
verification. Do not reopen between those phases.

```sh
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py close_pii_write_fence --all-makerspaces \
  --operation-kind decrypt_rollback --actor-id "$ACTOR_ID"
# Save printed UUID as $OPERATION; repeat for every makerspace and model.
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py decrypt_scoped_pii --makerspace "$MAKERSPACE_ID" \
  --model hardware_requests.HardwareRequest --batch-size 100 \
  --actor-id "$ACTOR_ID" --confirm-makerspace "$MAKERSPACE_ID" \
  --fence-operation "$OPERATION"
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py decrypt_scoped_pii --makerspace "$MAKERSPACE_ID" \
  --model hardware_requests.HardwareRequest --verify-only --actor-id "$ACTOR_ID"
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py decrypt_scoped_pii --global --verify-only --actor-id "$ACTOR_ID"
```

The command authenticates envelopes, validates legacy sizes/emails/uniqueness,
removes index artifacts atomically, and is resumable with `--resume-after-pk`.
Keep keys available through verification. After the global zero-envelope,
zero-index, zero-event-hash and platform-redaction proof, stop the enabled
fleet, set `PII_ENCRYPTION_ENABLED=False`, start only the disabled fleet, and
run read-only behavior/readiness checks. Only then reopen `$OPERATION`.

Only after that proof and disabled-fleet verification may a separately reviewed
schema migration restore bounded legacy fields or drop nullable event-hash and
blind-index schema. Retain wrapped DEK rows, broker authority, and search
material until encrypted backup retention expires.

## Key rotation, backup, and incident recovery

- **Per-makerspace DEK:** rotate through the audited service, then re-save/backfill
  that makerspace's mapped rows in batches. New envelopes use N+1 and old N
  envelopes remain readable by their embedded version. Verify no envelope
  references N before retaining it for backup retention or disabling it. The
  service refuses to disable N while a stored value or birth-date history still
  names it, and says which field does. No blind-index rebuild is needed because
  the search key is unchanged.
- **Local KEK:** follow the steps in
  [Rotate encryption and secret keys](how-to/rotate-keys.md#1-back-up-first).
  Take a backup first (`bash scripts/backup-now.sh`) and store the old key in the
  vault. Then configure new `PII_MASTER_KEY` plus old
  `PII_MASTER_KEY_PREVIOUS` and restart every process. Reads try the new key,
  then the previous one, so service continues. Run
  `bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py rewrap_pii_keys --actor-id <superadmin id> --dry-run`, then
  the same command without `--dry-run`. It re-wraps every space's DEKs, disabled
  versions included, one transaction each; opens each new wrapping with the new
  key alone before saving; and ends with `current=`, `left=` and `unreadable=`
  counts. It is resumable: run it again until `left=0`. Check with a last
  `--dry-run`. Remove the previous
  secret and restart only when it says `PII_MASTER_KEY_PREVIOUS can be removed`,
  and keep the old key in the vault until older backups expire. It exits with an
  error while a key is left or a key in use opens with neither secret. A
  whole-deployment restore brings back the master key of its own day, so rotate
  again after it. Rewrap
  changes only wrapped DEKs/broker metadata, not application envelopes or blind
  indexes.
- **AWS KMS:** use a rotating alias when possible. A move to another key
  re-encrypts wrapped DEKs and updates `broker_key_id`; verify unwrap before
  retiring old KMS authority. KMS outage is fail-closed: restore KMS access,
  not plaintext fallback.
- **Search HMAC:** stop intake/jobs, close a global `search_rotation` fence,
  stop the old fleet, retain the old vault secret, build N+1, reindex every
  generic Bloom/exact and EventRegistration hash, prove complete N+1 coverage,
  then atomically retire N/activate N+1. Replace `PII_SEARCH_HASH_KEY`, start
  an exclusively N+1-ready fleet, and only then reopen the same fence. Never
  run mixed-key traffic; preserve the old secret until relevant backups expire.

Maintain encrypted database backups and separately escrow broker/search
authority under least privilege. Regularly restore a production-like backup to
an isolated environment, restore the matching master/KMS permissions and search
secret, unwrap every retained DEK version, decrypt authorized samples, verify
the active fingerprint, and rehearse both a resume checkpoint and fenced
rollback. A restore missing wrapped-key rows, external KEK/KMS authority, or
search material must fail clearly and remain unavailable.

DEKs are cached in-process for `PII_DEK_CACHE_TTL_SECONDS` (default 300).
Rotation, rewrap, and disable invalidate the relevant cache; restart processes
after external authority changes. A generic HTTP 503 / “temporarily unavailable”
is expected for missing keys, unavailable KMS, corrupt/authentication-failed
envelopes, readiness fingerprint mismatch, or a closed write fence. Do not
expose internal cryptographic errors to callers. Preserve the fence, collect
non-secret timestamps/operation IDs, restore the correct authority from the
vault or backup, preflight all DEKs, and resume only after verification.
