"""The public page's answer about access, for one machine. No database."""
from types import SimpleNamespace

import pytest

from apps.machines.access_grants import access_needed


@pytest.mark.parametrize("is_open, quiz, needed", [(True, None, False), (False, None, True), (True, 5, True),
                                                   (False, 5, True)])
def test_access_is_needed_unless_the_machine_is_open_and_has_no_test(is_open, quiz, needed):
    assert access_needed(SimpleNamespace(open_to_all_members=is_open, required_quiz_id=quiz)) is needed
