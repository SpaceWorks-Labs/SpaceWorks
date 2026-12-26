"""A member's borrowing history with lending on, off and on again: what they still hold stays visible.

`shadow_cycle` cannot express this reader: the first switch line is read in both states and the refusal while lending is
off belongs to `request_workflow` (an inventory-only module follows the switch), so the proof is written out here.
"""
import pytest
from django.db import connection
from django.urls import reverse

from apps.hardware_requests.models import HardwareRequest
from tests.census.links_census_D13 import BACKEND, gate_sites
from tests.census.r18_support_census_D13 import member_row, seed_member
from tests.census.read_sites_census_D13 import observed
from tests.census.switches_census_D13 import set_feature, world
from tests.return_helpers import authenticated_client, make_issued_request, make_product

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_api_contract]

PATH = 'apps/hardware_requests/member_history_views.py'
READER = (PATH, 'MemberBorrowingHistoryView.get_queryset')
KEY = 'feature:loans.enabled'


def _lines():
    """The reader's switch lines, and the module guard ahead of each of its two refusals."""
    switch = sorted(line for (_, upstream), sites in gate_sites().items() if upstream == KEY
                    for path, function, line in sites if (path, function) == READER)
    source = (BACKEND / PATH).read_text(encoding='utf-8').splitlines()
    guards = [number for number, text in enumerate(source, 1)
              if text.strip() == 'require_module(space, "request_workflow")']
    return switch, guards


def test_history_keeps_an_item_still_held_while_lending_is_off():
    assert connection.get_autocommit()
    (switch_read, off_refusal, on_refusal), (current_guard, other_guard) = _lines()
    assert (current_guard, other_guard) == (off_refusal - 1, on_refusal - 1)
    space = world('d13-borrowing-history', {'request_workflow'}, features={'loans.enabled'})
    seed_member(space)
    member = member_row(space).user
    loan = make_issued_request(space, member, [(make_product(space), 1)])
    HardwareRequest.objects.filter(pk=loan.pk).update(requester=member, requester_username=member.username)
    client = authenticated_client(member)
    url = reverse('hardware_requests:member-borrowing-history', args=[space.pk])

    def get(period):
        response, trace = observed(lambda: client.get(url, {'period': period}))
        if response.status_code == 200:
            answer = [row['id'] for row in response.data['results']]
        else:
            answer = (response.status_code, str(response.data.get('code')), response.data.get('module'))
        return answer, {line for path, line in trace if path == PATH}, trace

    def on():
        for period in ('all', 'current'):
            answer, ran, trace = get(period)
            assert answer == [loan.pk], period
            assert {switch_read, other_guard, on_refusal} <= ran and off_refusal not in ran
            assert {(PATH, switch_read, KEY), (PATH, on_refusal, KEY)} <= trace.switches

    refused = (404, 'module_disabled', 'request_workflow')
    on()
    set_feature(space, 'loans.enabled', on=False)

    answer, ran, trace = get('current')  # the item is still out: it is listed, no guard refuses
    assert answer == [loan.pk]
    assert switch_read in ran and not {current_guard, off_refusal, other_guard, on_refusal} & ran
    assert (PATH, switch_read, KEY) in trace.switches

    answer, ran, _ = get('all')
    assert answer == refused
    assert {switch_read, other_guard} <= ran and on_refusal not in ran

    HardwareRequest.objects.filter(pk=loan.pk).update(status=HardwareRequest.Status.RETURNED)
    answer, ran, _ = get('current')  # nothing left out: the module guard answers, ahead of the switch's own line
    assert answer == refused
    assert {switch_read, current_guard} <= ran and off_refusal not in ran
    HardwareRequest.objects.filter(pk=loan.pk).update(status=HardwareRequest.Status.ISSUED)

    set_feature(space, 'loans.enabled', on=True)
    on()
