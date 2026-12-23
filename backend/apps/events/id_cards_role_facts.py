"""Everything badge-role detection needs about many registrations, read once per event (B02-F4)."""

class RoleFacts:
    def __init__(self, event, registrations, *, badges):
        from .contributions.crew_reads import crew_kinds, crew_labels
        ids = [row.pk for row in registrations]
        members = {row.member_id for row in registrations if row.member_id}
        self.badges = badges
        self.crew, self.kinds = crew_labels(event, ids), crew_kinds(event, ids)
        self.assigned, self.speakers = {}, set()
        if not members:
            return
        from .speaker_identity_models import EventSpeaker
        self.speakers = set(EventSpeaker.objects.filter(event=event, user_id__in=members).values_list(
            "user_id", flat=True))
        if badges:
            from .contributions.models_roles import EventRoleAssignment
            for member_id, role in EventRoleAssignment.objects.filter(
                    event=event, member_id__in=members, state="approved").values_list("member_id", "role"):
                self.assigned.setdefault(member_id, set()).add(role)
