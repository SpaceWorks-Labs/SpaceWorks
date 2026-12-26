"""Messages that tell a person what happened to their own data (decisions 2362 and 2364).

A space chooses who hears about its work. These messages are not about its work: they answer the person's own request, or
warn them about one they never made. So the space's choice of recipients does not stop them, and neither does an ended
membership. The person's own choice of channels still counts.
"""

OWN_DATA = {
    "membership.data_export": frozenset({"data_export_ready"}),
    "membership.erasure": frozenset({"erasure_recorded", "erasure_approved", "erasure_rejected"}),
}


def about_own_data(source_kind, event):
    return event in OWN_DATA.get(source_kind, ())
