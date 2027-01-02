"""The control panel is off after an install, so a step may not need it without saying how to open it (aud-docs-people r4 F1)."""
import re

from tests.docs.test_docs_name_real_things import living_pages
from tests.docs.test_people_docs import read

# These pages are about the control panel itself, or list what the installer asks about it.
ABOUT_IT = {"docs/how-to/reverse-proxy-and-control-plane.md", "docs/hosting/security.md", "docs/install-and-update.md",
            "docs/self-hosting.md"}
STEP = re.compile(r"^ *\d+\. .*(?:\n(?! *(?:\d+\.|[-|#>]) ?)(?=\S| +\S).*)*", re.M)


def steps_through_the_panel(text):
    return [step for step in STEP.findall(text)
            if re.search(r"/control/|control p(?:anel|lane)", step) and "reaching-the-control-plane" not in step
            and not re.search(r"\b(?:closed|off)\b", step)]


def test_no_step_needs_the_panel_that_is_off():
    wrong = {name: found for name in living_pages() if name.startswith(("docs/how-to/", "docs/hosting/", "docs/runbooks/",
                                                                         "docs/deploy/", "docs/tutorials/", "docs/user-guides/"))
             and name not in ABOUT_IT and (found := steps_through_the_panel(read(name)))}
    assert wrong == {}, wrong


def test_the_old_step_would_be_found():
    assert steps_through_the_panel("1. Sign in at `/control/` and\n   open **Makerspaces**.\n2. Wait.\n") == [
        "1. Sign in at `/control/` and\n   open **Makerspaces**."]
