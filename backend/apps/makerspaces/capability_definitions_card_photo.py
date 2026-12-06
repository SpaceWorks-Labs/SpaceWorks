"""JOIN-D (decisions 11-14): the member card photo switches.

* `cards.profile_photo` -- on by default: a member may copy their ACCOUNT profile photo onto their card here
  ("Use my profile photo for my card"), with this space's own consent. Off: the route answers 404 and the button is
  hidden; photos already on cards stay.
* `cards.photo_approval` -- OFF by default: a photo the member supplies (their own upload, a profile-photo copy or
  the join form's photo) waits as pending in the Requests hub and never prints until staff approve it. A photo staff
  supply themselves needs no review. Off: member photos go straight onto the card, as before.
"""


def definitions(feature):
    return (
        feature("cards.profile_photo", "membership", "Use my profile photo for my card",
                "Members can copy their account profile photo onto their member card here. The card keeps "
                "its own copy and this space's own consent.", default_enabled=True),
        feature("cards.photo_approval", "membership", "Staff approve member card photos",
                "A card photo a member supplies waits in the Requests hub and is not printed until staff "
                "approve it. Photos staff add themselves need no review."),
    )
