"""Decision 975 (join package): the join-order, auto-approval and Hold switches.

* `membership.join_order` -- a space (or one plan) may choose `request_first` (profile-only request, then the form
  after acceptance) or `direct` (automatic activation once the form and payment conditions are met). `form_first`
  is the shipped behaviour and needs no switch. OFF by default; with it off every join behaves as form-first.
* `membership.auto_approval` -- approve applications automatically when a typed list of conditions all hold
  (verified email or phone, age range, smart group, payment, invite code, unit); anything unmet waits for staff.
  OFF by default; the stored conditions are inert while it is off.
* `membership.hold_requests` -- staff can park a pending application on hold with a note and an optional expiry.
  OFF by default; a request already on hold stays resolvable when it is switched off.
"""


def definitions(feature):
    return (
        feature("membership.join_order", "membership", "Join order",
                "Choose whether applicants send a short request first and fill the form after acceptance, or join "
                "directly once the form and payment are done."),
        feature("membership.auto_approval", "membership", "Automatic approval",
                "Approve applications automatically when conditions you choose all hold; the rest wait for staff."),
        feature("membership.hold_requests", "membership", "Put applications on hold",
                "Park a pending application with a note and an optional expiry, then resume it later."),
    )
