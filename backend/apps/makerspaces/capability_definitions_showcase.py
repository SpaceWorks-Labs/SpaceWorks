"""Decisions 978-982: the space skills directory and projects gallery.

`membership.showcase` -- ON by default. Members find each other by what they can do (their self-declared
skills) and browse the projects of this space's members. Off: both routes answer 404 and the screens are hidden;
a member's own profile keeps showing their skills and projects, and staff hides are kept.
"""


def definitions(feature):
    return (
        feature("membership.showcase", "membership", "Skills directory and projects gallery",
                "Members find each other by the skills they declared and browse their projects. Staff can hide an "
                "abusive entry from this space's lists.", default_enabled=True),
    )
