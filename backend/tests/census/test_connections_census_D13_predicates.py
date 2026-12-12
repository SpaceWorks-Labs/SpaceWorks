"""Generated downstream predicates: real readers, audited settings, exact values."""
from importlib import import_module
from types import SimpleNamespace

import pytest

from tests.census.predicate_cases_census_D13 import predicate_cases
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.switches_census_D13 import world

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_api_contract]
CASES = predicate_cases()


@pytest.mark.parametrize('spec,upstream', CASES,
                         ids=[s.module + ':' + s.function + ':' + s.mode + '>' + key for s, key in CASES])
def test_generated_policy_predicate_reads_its_switch(spec, upstream):
    from django.db import connection
    assert connection.get_autocommit(), 'Commit fixture boundaries before settings HTTP requests (613)'
    space = world('d13-generated-predicate', set(spec.modules), features=set(spec.features))
    if spec.mode == 'notice':
        space.public_closed_notice = 'Closed for repairs'
        space.public_reopens_on = None
        space.save(update_fields=['public_closed_notice', 'public_reopens_on'])
    reader = getattr(import_module(spec.module), spec.function)
    machine = None
    if spec.mode == 'machine_resource':
        from apps.machines.models import Machine, MachineType
        machine_type = MachineType.objects.create(makerspace=space, name='D13 lathe', slug='d13-lathe')
        machine = Machine.objects.create(makerspace=space, machine_type=machine_type, name='D13 lathe')

    def call():
        space.refresh_from_db()
        if spec.mode in {'space', 'notice'}:
            return reader(space)
        if spec.mode == 'receipt':
            return reader(space, 'receipt')
        if spec.mode in {'member_domain', 'ticket_domain'}:
            return reader(space, 'member_cards' if spec.mode == 'member_domain' else 'event_ticket')
        fields = {'makerspace': space}
        if spec.mode == 'machine_resource':
            fields['machine_id'] = machine.pk
        if spec.mode == 'member_audience':
            fields['registration_audience'] = 'members'
        if spec.mode == 'member_scope':
            fields['scope'] = 'member_cards'
        return reader(SimpleNamespace(**fields))

    from tests.census.switches_census_D13 import upstream_switch
    expected_off = spec.on if upstream_switch(upstream)[0] == 'none' else spec.off
    reader_cycle(space, upstream, call, expected_on=spec.on, expected_off=expected_off,
                 readers={(spec.path, spec.function)},
                 retained=() if machine is None else (type(machine).objects.filter(pk=machine.pk),))
    if spec.mode == 'notice':
        space.refresh_from_db()
        assert (space.public_closed_notice, space.public_reopens_on) == ('Closed for repairs', None)
