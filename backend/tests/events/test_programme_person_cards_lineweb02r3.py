"""Line-web-02-r3 F5: mentor and judge cards keep only this deployment's profile and photo paths."""
from apps.events.submissions.gallery_projection import public_person_card

PHOTO = "/api/v1/public/event-programmes/0f8fad5b-d9cb-469f-a165-70867728950e/member-cards/7c9e6679-7425-40de-944b-e07fc1f90ae7/photo/"


def test_a_script_or_off_site_link_is_dropped_and_the_name_kept():
    card = public_person_card({"display_name": "Ada", "profile_url": "javascript:alert(1)", "photo_url": "https://evil.test/x.png"})
    assert card == {"display_name": "Ada"}
    assert public_person_card({"display_name": "Lin", "profile_url": "https://evil.test/lin"}) == {"display_name": "Lin"}


def test_a_handle_path_and_card_photo_pass_and_a_nameless_card_is_skipped():
    card = public_person_card({"display_name": "Ada", "profile_url": "/ada.l", "photo_url": PHOTO, "member_id": 4})
    assert card == {"display_name": "Ada", "profile_url": "/ada.l", "photo_url": PHOTO}
    assert public_person_card({"profile_url": "/ada"}) is None
