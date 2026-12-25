# Runbooks

One page per incident. Each has the same five parts: what you see, the first safe check, what to do, how to
confirm it worked, and when to stop and get help.

| What happened | Runbook |
| --- | --- |
| "Deployment backup failed" email, or the backup check is red | [A backup failed](backup-failure.md) |
| Data is lost or damaged | [Restore](restore.md) |
| A key leaked, or a planned rotation | [Rotate a key](key-rotation.md) |
| Email, reminders or exports stopped arriving | [Stuck jobs](stuck-jobs.md) |
| Event places stay held after their RSVP date | [Event offers could not be closed](event-offers.md) |
| Uploads fail, or the server's disk is full | [Storage is full](storage-full.md) |
| An update did not finish | [A failed upgrade](failed-upgrade.md) |
| Every page answers 503 | [The recovery gate is closed](recovery-gate.md) |

The platform sends these alerts to superadmins, by email:

| Alert | Meaning | Runbook |
| --- | --- | --- |
| `backup_failed` | The whole-deployment backup failed | [A backup failed](backup-failure.md) |
| `space_backup_failed` | The backup of one space failed, or its stored file is damaged | [A backup failed](backup-failure.md) |
| `tenant_import_failed` | Importing a moved space failed | [Restore](restore.md#a-moved-space-failed-to-import) |
| `event_offer_expiry_failed` | The offers of an event could not be closed | [Event offers could not be closed](event-offers.md) |
| `failure_escalated` | An integration has kept failing for 24 hours | [Stuck jobs](stuck-jobs.md) |

Run the commands from the install directory, as the install owner. They are written for the bundled Docker
install. With an outside database, the launcher is the same and the database commands use your provider.
