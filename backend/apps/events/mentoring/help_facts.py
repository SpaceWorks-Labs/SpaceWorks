"""What a help list needs about its reader and its event, read once for the whole page."""
from datetime import timedelta
from functools import cached_property

from django.utils import timezone

from apps.events.contributions.ports import ports

from .models_queue import EventHelpRequest
from . import policy


class HelpFacts:
    def __init__(self, *, actor, event, team_ids=()):
        self.actor, self.event, self.team_ids = actor, event, tuple(team_ids)
        self._open = {}
        self._eligible = {}

    @cached_property
    def queue_manager(self):
        return policy.queue_manager(self.actor, self.event)

    @cached_property
    def mentor(self):
        return policy.mentor_for(self.actor, self.event)

    @cached_property
    def aliases(self):
        return ports().teams.aliases(event_id=self.event.pk, team_ids=self.team_ids)

    def alias(self, row):
        if row.team_id is None or row.team_id not in self.team_ids:
            return policy.request_alias(row, self.event)
        return self.aliases[row.team_id]

    def eligible(self, row):
        """One eligibility check per team and request shape; drop-ins cost nothing."""
        assignment, profile = self.mentor
        key = (row.team_id, row.raised_by_id if row.team_id is None else None,
               tuple(row.type.skill_tags), row.exclusive_until)
        if key not in self._eligible:
            self._eligible[key] = policy.request_eligible(assignment=assignment, profile=profile, row=row,
                skill_tags=row.type.skill_tags, priority_until=row.exclusive_until)
        return self._eligible[key]

    def position(self, row):
        run = row.practice_run_id
        if run not in self._open:
            self._open[run] = list(EventHelpRequest.objects.filter(
                event=self.event, state="open", practice_run_id=run).values_list("priority", "created_at", "pk"))
        return sum(1 for priority, created, pk in self._open[run]
                   if priority > row.priority or (priority == row.priority and (created, pk) <= (row.created_at, row.pk)))

    @cached_property
    def wait_estimate(self):
        # A measured estimate is omitted until there are five completed responses.
        completed = EventHelpRequest.objects.filter(event=self.event, practice_run_id__isnull=True,
            first_claimed_at__isnull=False, created_at__gte=timezone.now() - timedelta(hours=4))[:100]
        waits = [(item.first_claimed_at - item.created_at).total_seconds() for item in completed]
        if len(waits) < 5:
            return "Not enough recent data for an estimate"
        return f"Recent first response: {round(sum(waits) / len(waits) / 60)} min"
