"""backend-B21 r3 F2: what staff write when an item comes back is treated alike on the return and on the loan."""
import json

import pytest

from apps.data_export.datasets import DATASETS
from apps.data_export.subject_archive import project_subject_row
from apps.data_export.types import Fidelity
from apps.hardware_requests.models import HardwareRequest, PublicToolLoan, ReturnEvent

BORROWER, STAFF = 7, 8


def _copied(label, row):
    dataset = next(d for d in DATASETS.values() if d.model == label and d.fidelity is Fidelity.PORTABLE)
    return json.dumps(project_subject_row(dataset, row, BORROWER), default=str)


@pytest.mark.parametrize(("actor", "times"), [(STAFF, 0), (BORROWER, 1)])
def test_the_remark_is_in_the_borrowers_file_only_when_they_wrote_it(actor, times):
    request = HardwareRequest(pk=3, makerspace_id=4, requester_id=BORROWER)
    remark = "Handle chipped, looks careless"
    loan = PublicToolLoan(pk=1, makerspace_id=4, request=request, requester_id=BORROWER, return_notes=remark)
    event = ReturnEvent(pk=2, makerspace_id=4, request=request, actor_id=actor, remark=remark)
    text = _copied("hardware_requests.PublicToolLoan", loan) + _copied("hardware_requests.ReturnEvent", event)
    assert text.count(remark) == times
