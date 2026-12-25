# Event offers could not be closed

**You see:** an `event_offer_expiry_failed` alert, "Event offers could not be closed". For one event with applications,
the sweep that runs every five minutes failed to lock answers at application close, to renew a missed offer, or to
expire offers past their RSVP date. Until it succeeds, places can stay held by people who did not reply and the
waiting list may not move. If renewing failed, offers that were missed for more than an hour are kept, not expired.

## First safe check

```bash
bash scripts/spaceworks-compose.sh bundled ps
bash scripts/spaceworks-compose.sh bundled logs --since 7h worker | grep -A30 "programme offer"
```

The log line says which step failed (`freeze`, `renewal` or `expiry`), and the traceback under it says why.

## What to do

1. **The database or another service was briefly unavailable:** nothing. The next sweep tries again.
2. **The same error repeats:** fix its cause, for example finish an interrupted upgrade or restore a missing
   encryption key. Then run the sweep now instead of waiting.

   ```bash
   bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py run_scheduled_tasks --task event-admission-deadlines
   ```

Do not change application states in the database. The sweep sends the notices and hands the place to the next person.

A space that is being moved is skipped without raising this alert, and an alert already open is not closed by
that skip. If the move is cancelled, offers that were still running get the frozen time back, up to the start of the
event.

## Confirm it worked

No new `programme offer` error appears after the next sweep. The alert then closes by itself; no message is sent for
that. While it stays open it is sent again every six hours, and `failure_escalated` follows after 24 hours.

## Get help when

The same step still fails after its cause seems fixed. Keep the worker log with the whole traceback.
