"""JSON grammars absent from ORM metadata, sampled from their real input fields.

No arbitrary nonempty dict repairs a blank JSON error. Unrepresented snapshots,
consent/proof documents and profile references remain honest adapter failures.
"""


def json_values(model, world):
    from tests.census.adapters.d07_inputs import sample

    label = model._meta.label
    if label == "events.EventBroadcast":
        from apps.events.serializers_broadcasts import BroadcastDraftContentSerializer
        fields = BroadcastDraftContentSerializer().fields
        selected = {"statuses": fields["statuses"]}
    elif label == "bookings.BookingBroadcast":
        from apps.bookings.serializers_broadcasts import BookingBroadcastInputSerializer
        fields = BookingBroadcastInputSerializer().fields
        selected = {"statuses": fields["statuses"]}
    elif label == "devices.AdapterBinding":
        from apps.devices.serializers_adapter import BindingCreateSerializer
        fields = BindingCreateSerializer().fields
        selected = {"capabilities": fields["capabilities"]}
    else:
        return {}
    values = {name: sample(field, world, name) for name, field in selected.items()}
    if label == "events.EventBroadcast":
        # The routes address a v2 composer draft made by the real composer (workflow_rows), whose audience is the real
        # `registered` status; the first sampled choice (`pending_approval`) is valid too, so agree with the draft instead.
        values["statuses"] = ["registered"]  # still run through the real field validators just below
    # A sampler returning syntactically plausible JSON is insufficient. Run the
    # actual container, child and vocabulary validators before model.full_clean.
    for name, field in selected.items():
        field.run_validation(values[name])
    return values
