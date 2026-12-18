"""REVIEW-960 F4: `$` in the video-id patterns accepts a trailing newline, and `parse_qs` decodes `%0A`."""
from apps.makerspaces.public_page_sections_extra import embed_url, parse_video


def test_youtube_watch_id_with_encoded_newline_is_refused():
    url = "https://www.youtube.com/watch?v=abcdefghijk%0A"
    assert parse_video(url) is None
    assert embed_url(url) is None or "\n" not in embed_url(url)
