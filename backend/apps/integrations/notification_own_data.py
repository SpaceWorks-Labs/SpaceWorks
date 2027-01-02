"""Messages that tell a person what happened to their own data (decisions 2362 and 2364).

A space chooses who hears about its work. These messages are not about its work: they answer the person's own request, or
warn them about one they never made. So the space's choice of recipients does not stop them, and neither does an ended
membership. The person's own choice of channels still counts.

By e-mail they also pass the space's channel settings and its `email` module (decision 2378): with untouched settings no
channel would be left. A verified address is still needed.
"""

OWN_DATA = {
    "membership.data_export": frozenset({"data_export_ready"}),
    "membership.erasure": frozenset({"erasure_recorded", "erasure_approved", "erasure_rejected"}),
}


MAILS = frozenset(("membership", event) for events in OWN_DATA.values() for event in events)


def own_data_mail(stream, event):
    """The same messages, for the mail gates that know only a stream and an event."""
    return (stream, event) in MAILS


def about_own_data(source_kind, event):
    return event in OWN_DATA.get(source_kind, ())
