"""Changed intent under the same key for keyed receipts (round 6/7).

Split from d02_keyed.py (300-line ceiling). ``require_single_intent`` is review
R1 finding 2: a stored ``expected_version`` intent is a replay contract only
when it IS the writer's whole input; a multi-field body whose guard compares
only expected_version would silently replay a different intent.
"""
from tests.census.adapters.d02_keyed import STORED_INTENT, KeyedReceiptContract


def require_single_intent(request, contract):
    from tests.census.adapters.d02_replay import KEYS
    from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter
    if not isinstance(contract, KeyedReceiptContract) or contract.stored_field not in STORED_INTENT:
        return
    fields = getattr(request.prepared.serializer, "fields", None) or {}
    writable = {name for name, field in fields.items() if not field.read_only} - KEYS
    if writable != {contract.stored_field}:
        raise UnsupportedAdapter(
            f"stored intent compares one field of a multi-field body: {contract.stored_field} of {sorted(writable)}")


def changed_intent(request, contract):
    """Another valid intent under the SAME key when no expected_version is sent.

    The keyed digests recognised above hash the whole validated body, so any
    other client-writable top-level value is a changed intent. Candidates are
    tried in sorted order and each must pass the route's full serializer; the
    operation identity never changes (ReplayRequest.changed enforces it).
    """
    from tests.census.adapters.d02_replay import KEYS
    from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter
    if not isinstance(contract, KeyedReceiptContract):
        raise UnsupportedAdapter(f"stored digest requires writable {contract.changed_field}")
    tried = []
    for name in sorted(request.body):
        value = request.body[name]
        if name in KEYS:
            continue
        if isinstance(value, bool) or value is None:
            options = [not value] if isinstance(value, bool) else []
        elif isinstance(value, int):
            options = [value + 1]
        elif isinstance(value, str):
            options = [value + "-d02", value[:-1] + ("b" if value[-1:] != "b" else "c")] if value else ["d02"]
        elif isinstance(value, list):
            # A shorter selection is another intent under the same key; it must still pass the serializer
            # (min_length / allow_empty), and a one-element list has no shorter valid neighbour.
            options = [value[:-1]] if len(value) > 1 else []
        else:
            options = []
        for option in options:
            try:
                return request.changed({name: option})
            except UnsupportedAdapter as error:
                tried.append(f"{name}: {error}"[:120])
    raise UnsupportedAdapter(f"No valid changed intent under the same key: {tried}")


# view -> the one body fact whose change is the changed intent, where expected_version cannot be (a bumped version is
# refused as a plain 400 or replays before the receipt is consulted). Each value is another VALID body fact; the
# route's full serializer still runs on it (ReplayRequest.changed) and the operation identity never changes.
INTENTS = {
    # services_pos.py:87-91 hashes the payment reference into the keyed sale intent.
    "apps.shop.views_staff_pos.ShopPosSaleView": {"reference": "D02 changed POS reference"},
    "apps.events.contributions.views_sponsor_management.SponsorListView": {"label": "D02 changed event sponsor"},
    "apps.events.contributions.views_sponsor_management.SponsorDetailView": {"label": "D02 changed event sponsor"},
    # orders_checkout.py:110-116 fingerprints the ticket selection, including the nested quantity.
    "apps.events.views_ticketing_orders.MemberEventOrderCreateView": {("tickets", 0, "quantity"): 2},
    # seed_installation.install_to_event digests [event, kind, seed_id, seed_version, theme, stock] (expected_version is
    # a precondition only): the same seed under the other theme is another command under the same key.
    "apps.events.certificates.seed_views.SeedInstallView": {"theme": "dark"},
    # library_capture.capture pins expected_version to 0 for a new template (400 before the receipt is read) and digests
    # the template name.
    "apps.events.certificates.library_views.LibraryCaptureView": {"name": "D02 changed capture name"},
    # create_composer digests the whole composer payload under broadcast.create (expected_version is the constant 0, not
    # client input): another subject under the same key is another command, refused 409 idempotency_conflict.
    "apps.events.views_broadcasts.EventBroadcastListView": {"subject": "D02 changed broadcast subject"},
}
