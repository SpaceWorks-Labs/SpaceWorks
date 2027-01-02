from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.db import IntegrityError

from apps.events import short_links


@pytest.mark.parametrize("constraint", ["events_eventshortlink_code_key", "unrelated_constraint"])
def test_short_link_creation_retries_only_a_code_collision(constraint):
    event = SimpleNamespace(makerspace_id=31)
    created = object()
    error = IntegrityError()
    error.__cause__ = Exception()
    error.__cause__.diag = SimpleNamespace(constraint_name=constraint)

    with (
        patch.object(short_links.transaction, "atomic", side_effect=nullcontext),
        patch.object(short_links, "new_code", side_effect=["AAAAAAA", "BBBBBBB"]),
        patch.object(short_links.EventShortLink.objects, "create", side_effect=[error, created]) as create,
    ):
        if constraint == "unrelated_constraint":
            with pytest.raises(IntegrityError) as failure:
                short_links._insert(event, object())
            assert failure.value is error
            assert create.call_count == 1
        else:
            assert short_links._insert(event, object()) is created
            assert [call.kwargs["code"] for call in create.call_args_list] == ["AAAAAAA", "BBBBBBB"]
