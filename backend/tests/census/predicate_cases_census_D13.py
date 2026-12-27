"""Independent predicate contracts: (reader, input, prerequisites, on, off).

These are policy predicates, not workflow writes. The input modes supply precisely
the loaded relation each predicate accepts; they never invent a saved subject ID.
Contracts come from each reader's documented switch policy, not a first execution.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Predicate:
    module: str
    function: str
    mode: str
    modules: tuple
    features: tuple
    on: object = True
    off: object = False

    @property
    def path(self):
        return self.module.replace('.', '/') + '.py'


PREDICATES = (
    Predicate('apps.accounts.services_staff_invitations', 'onboarding_available', 'space',
              ('email',), ('staff.invitations',)),
    Predicate('apps.bookings.admission', 'machine_repairs_apply', 'machine_resource', ('machines',), ()),
    Predicate('apps.bookings.admission', 'machine_time_booking_off', 'machine_resource',
              ('machines',), ('machines.time_booking',), False, True),
    Predicate('apps.bookings.admission', 'room_outages_apply', 'relation',
              ('bookings',), ('bookings.room_maintenance',)),
    Predicate('apps.bookings.included_hours_ledger', 'applies', 'space', ('bookings', 'membership'), ()),
    Predicate('apps.card_designs.switches', 'programmes_on', 'space', ('membership',), ('membership.id_programmes',)),
    Predicate('apps.card_designs.switches', 'event_cards_on', 'space', ('events',), ('events.id_cards',)),
    Predicate('apps.card_designs.switches', 'badge_designer_on', 'space', ('events',),
              ('events.id_cards', 'events.badge_designer')),
    Predicate('apps.card_designs.switches', 'role_badges_on', 'space', ('events',),
              ('events.id_cards', 'events.role_badges')),
    Predicate('apps.card_designs.switches', 'staff_cards_on', 'space', ('membership',), ('membership.staff_cards',)),
    Predicate('apps.card_designs.switches', 'cutout_on', 'space', (), ('cards.photo_cutout',)),
    Predicate('apps.card_designs.switches', 'domain_on', 'member_domain', ('membership',), ()),
    Predicate('apps.card_designs.switches', 'domain_on', 'ticket_domain', ('events',), ('events.ticket_designs',)),
    Predicate('apps.card_designs.switches', 'scope_enabled', 'member_scope', ('membership',), ()),
    Predicate('apps.card_designs.holders_member', 'switched_on', 'relation', ('membership',), ()),
    Predicate('apps.events.audience_default', 'needs_fallback', 'member_audience',
              ('membership',), (), False, True),
    Predicate('apps.events.inline_forms', '_reimbursements_live', 'relation', ('event_reimbursements',), ()),
    Predicate('apps.events.reimbursement_gate', 'reimbursement_module_available', 'space',
              ('event_reimbursements',), ()),
    Predicate('apps.events.venue_state', 'bookings_apply', 'relation', ('bookings',), ()),
    Predicate('apps.events.linked_booking_notices', '_on', 'space', ('events', 'bookings'), ()),
    Predicate('apps.maintenance.repairs.room_outage_notices', '_on', 'space', ('bookings',), ('bookings.room_maintenance',)),
    Predicate('apps.machines.downtime', '_on', 'relation', ('machines',), ('machines.maintenance',)),
    Predicate('apps.machines.lockout', 'lockout_active', 'space', ('machines',), ('machines.maintenance',)),
    Predicate('apps.makerspaces.closed_notice', 'public_notice', 'notice', (),
              ('public_site.closed_notice',), {'text': 'Closed for repairs', 'reopens_on': None}, None),
    Predicate('apps.operations.legal_pages', 'space_pages_enabled', 'space', (), ('legal.space_pages',)),
    Predicate('apps.payments.maker_checker', 'requires_confirmation', 'space', (), ('billing.maker_checker',)),
    Predicate('apps.payments.numbering_fy_receipts', 'applies', 'receipt', (), ('billing.fy_receipts',)),
    Predicate('apps.payments.online_settlement', 'flags_on', 'relation', (), ('billing.capture_flags',)),
    Predicate('apps.payments.reminders', '_eligible', 'space', (), ('billing.reminders',)),
    Predicate('apps.shop.consumable_costs', 'costing_enabled', 'space', ('shop',), ('inventory.consumables',)),
)


def predicate_cases():
    from apps.makerspaces.module_registry import with_dependencies
    from tests.census.links_census_D13 import gate_sites
    sites = gate_sites()
    cases = []
    for spec in PREDICATES:
        upstreams = {key for (_, key), rows in sites.items()
                     if any((p, f) == (spec.path, spec.function) for p, f, _ in rows)}
        intended = set(spec.modules) | {'feature:' + key for key in spec.features}
        for key in sorted(upstreams & intended):
            if not key.startswith('feature:') and any(
                    key != module and key in with_dependencies({module}) for module in spec.modules):
                continue  # Cannot uninstall a required parent while retaining its dependent.
            cases.append((spec, key))
    return tuple(cases)
