"""Paging helper of the direct-loan member list (split out of direct_loan_views.py, persona-fx-lending-r3)."""


class _MembersThenGuests:
    """Members stay a lazy queryset (the paginator counts and slices in SQL); the few live guest-pass rows follow."""

    def __init__(self, members, guests):
        self.members, self.guests = members, guests

    def count(self):
        return self.members.count() + len(self.guests)

    __len__ = count

    def __getitem__(self, key):
        if not isinstance(key, slice):
            raise TypeError("only slices are supported")
        total = self.members.count()
        start, stop, _ = key.indices(total + len(self.guests))
        rows = list(self.members[start:min(stop, total)]) if start < total else []
        return rows + self.guests[max(start - total, 0):max(stop - total, 0)]
