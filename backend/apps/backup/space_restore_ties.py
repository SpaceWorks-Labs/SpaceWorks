"""Rows a database guard ties to one person, and who holds them after a merge (B16-r2 F3).

A certificate must name the member of its registration, a team seat the member of its
application, and so on: such a guard refuses the row when the two differ. A merge moves
each table by its own rule, so tied rows are decided together here: all go to the survivor,
unless one of them would take a place the survivor already holds, and then all stay on the
merged account. ``TIES`` lists what the guards compare; a test reads the guards and refuses
a tie that is missing.
"""

from collections import defaultdict

from django.apps import apps

_REGISTRATION = (("registration",), "events.EventRegistration", "member")
_APPLICATION = (("application",), "events.HackathonApplication", "member")
_ASSIGNMENT = (("assignment",), "events.StageFormAssignment", "owner_member")
# (label, person field) -> the rows whose person it must equal: (path of keys, label, person field).
TIES = {
    ("events.EventAttendanceCertificate", "recipient_member"): (
        _REGISTRATION, (("role_assignment",), "events.EventRoleAssignment", "member")),
    ("events.HackathonApplication", "member"): (_REGISTRATION,),
    ("events.HackathonTeamMember", "member"): (
        _APPLICATION, (("team",), "events.HackathonTeam", "leader")),  # an active leader holds a seat
    ("events.EventStageMilestone", "member"): (_REGISTRATION, _APPLICATION),
    ("events.StageFormAssignment", "owner_member"): (_REGISTRATION, _APPLICATION),
    ("events.StageFormResponse", "owner_member"): (_ASSIGNMENT,),
    ("events.StageFormAsset", "owner_member"): (_ASSIGNMENT,),
    ("events.ParticipantSponsorResumeConsent", "member"): (
        (("participant_asset",), "events.HackathonParticipantAsset", "member"),),
    ("event_reimbursements.GrantRequest", "member"): (_REGISTRATION, _APPLICATION),
    ("event_reimbursements.ReimbursementClaim", "member"): (
        (("award", "request"), "event_reimbursements.GrantRequest", "member"),),
    ("event_reimbursements.ClaimAttendanceAttestation", "owner_member"): (
        _REGISTRATION, (("claim",), "event_reimbursements.ReimbursementClaim", "member")),
}
# Its guard ties the chosen profile to the person, but a person's membership never waits for
# it: when the two part, the presentation comes back without the choice (``space_restore_merges``).
PRESENTATION = "events.EventMemberPresentation"
TIED = frozenset(TIES) | {(label, name) for parents in TIES.values() for _path, label, name in parents}


class TiedRows:
    """Who each tied row of one archive belongs to; ``of`` answers None for an unmerged person."""

    def __init__(self, archive, survivor, slots_of, rule_of):
        self._archive, self._survivor = archive, survivor
        self._slots_of, self._rule_of = slots_of, rule_of
        self._index, self._decided = {}, None

    def of(self, label, field_name, pk):
        if self._decided is None:
            self._decided = self._decide()
        return self._decided.get((label, field_name, str(pk)))

    def taken(self, label):
        """The unique places the archive's tied rows of ``label`` hold after the decision."""
        if self._decided is None:
            self._decided = self._decide()
        return self._taken[label]

    def _row(self, label, pk):
        if label not in self._index:
            self._index[label] = {str(row["pk"]): row for row in self._archive.rows(label)}
        return self._index[label].get(str(pk))

    def _parent(self, label, row, path, parent_label):
        for name in path:
            value = row["fields"].get(name)
            if value in (None, ""):
                return None
            label = apps.get_model(label)._meta.get_field(name).related_model._meta.label
            row = self._row(label, value)
            if row is None:
                return None
        assert label == parent_label, (label, parent_label)
        return row

    def _decide(self):
        people, group = {}, {}
        for label, name in sorted(TIED):
            for row in self._archive.rows(label):
                if row["fields"].get(name) not in (None, ""):
                    people[label, name, str(row["pk"])] = int(row["fields"][name])
                    group[label, name, str(row["pk"])] = (label, name, str(row["pk"]))

        def root(node):
            while group[node] != node:
                node = group[node]
            return node

        for (label, name), parents in TIES.items():
            for row in self._archive.rows(label):
                node = (label, name, str(row["pk"]))
                for path, parent_label, parent_name in parents if node in people else ():
                    parent = self._parent(label, row, path, parent_label)
                    other = (parent_label, parent_name, str(parent["pk"])) if parent else None
                    if other in people and self._survivor(people[other]) == self._survivor(people[node]):
                        group[root(node)] = root(other)
        members = defaultdict(list)
        for node in people:
            members[root(node)].append(node)
        self._taken, decided, open_groups = defaultdict(set), {}, []
        for nodes in members.values():
            if any(self._survivor(people[node]) != people[node] for node in nodes):
                open_groups.append(nodes)
            else:
                self._hold(nodes, people)
        for nodes in open_groups:
            decided.update(self._place(nodes, people))
        return decided

    def _place(self, nodes, people):
        survivor = self._survivor(people[nodes[0]])
        # History alone stays where it was; anything that moves in a merge takes the rest along.
        moves = any(self._rule_of(label, name) != "keep_on_shell" for label, name, _pk in nodes)
        places = {node: survivor for node in nodes}
        if survivor in {people[node] for node in nodes} or moves:
            if not any(self._taken[label] & self._slots(label, name, pk, survivor) for label, name, pk in nodes):
                self._hold(nodes, places)
                return places
        shell = min(person for person in (people[node] for node in nodes) if person != survivor)
        places = {node: shell for node in nodes}
        self._hold(nodes, places)
        return places

    def _slots(self, label, name, pk, person):
        return self._slots_of(label, name, self._row(label, pk)["fields"], person)

    def _hold(self, nodes, people):
        for label, name, pk in nodes:
            self._taken[label] |= self._slots(label, name, pk, people[label, name, pk])
