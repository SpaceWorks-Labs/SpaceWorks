# Stuck jobs

**You see:** email, reminders, exports or backups stop, while the website still works. The scheduler check on the
Platform dashboard warns, or a `failure_escalated` alert says an integration has failed for 24 hours.

## First safe check

```bash
bash scripts/spaceworks-compose.sh bundled ps
bash scripts/spaceworks-compose.sh bundled logs --tail 200 worker beat
bash scripts/spaceworks-compose.sh bundled exec redis redis-cli llen celery
```

The last command prints how many jobs are waiting. Run it twice, a minute apart. A number that only grows means the
worker is not keeping up.

## What to do

1. **The worker or scheduler is not running, or stopped logging:** restart both. Waiting jobs are kept.

   ```bash
   bash scripts/spaceworks-compose.sh bundled restart worker beat
   ```
2. **One integration fails** (`failure_escalated`): open its settings and use the test button. Fix the credential, or
   switch the channel off until the provider is back.
3. **One scheduled job did not run:** run it by name. A wrong name prints the list of names, and
   [Background jobs](../architecture/background-jobs.md) says what each job does.

   ```bash
   bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py run_scheduled_tasks --task <name>
   ```
4. **Redis is out of memory or down:** see [Redis](../architecture/redis.md).

Do not empty the Redis queue. That deletes work people are waiting for.

## Confirm it worked

The queue length falls, a test email arrives, and the scheduler check is green within 15 minutes.

## Get help when

The worker stops again after a restart, or the same job fails each time. Keep the worker log.
