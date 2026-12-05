class InsufficientStock(Exception):
    pass


class UnitOwnedStock(InsufficientStock):
    """An individual item's counts are its units: a bucket-only move would be erased by the next unit change."""


class UnitReserved(InsufficientStock):
    """The unit is the shelf copy an accepted request or waitlist offer is holding; it cannot leave the shelf."""
