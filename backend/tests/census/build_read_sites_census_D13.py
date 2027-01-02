"""Regenerate source inventories only; never executes Django, a reader or a test.

Run from backend with `python -m tests.census.build_read_sites_census_D13`.
Named gaps are obligations, not exemptions from either completion guard.
"""
import ast
import hashlib
import json
from collections import Counter
from functools import lru_cache
from pathlib import Path

from tests.census.links_census_D13 import BACKEND, gate_sites, gate_links, source_reads
from tests.census.read_sites_census_D13 import READ_PROOFS

HERE = Path(__file__).parent
FACTS = {
    'accounts': 'An active person/staff invitation with the correct authority, factor and redemption state is needed.',
    'admin_api': 'An admitted scoped request or valid serializer mutation and its exact retained subject/result are needed.',
    'bookings': 'A real room or linked machine reservation, permitted actor and applicable admission/term state are needed.',
    'boxes': 'A real scoped QR/box or valid box mutation with exact evidence/checklist state is needed.',
    'card_designs': 'A real holder/design/job or configured wallet platform in the relevant domain is needed.',
    'devices': 'A real operation/binding/principal with live capability authority and exact adapter state is needed.',
    'events': 'An admitted event/programme subject, correct permission and valid lifecycle/payload state are needed.',
    'hardware_requests': 'A genuine request/operation in the decided workflow state with required QR/evidence is needed.',
    'integrations': 'A valid addressed envelope/channel or source row with consent, ownership and exact recipient effect is needed.',
    'inventory': 'A genuine scoped inventory/public-discovery subject and exact count/visibility projection are needed.',
    'machines': 'A real machine/job/type with applicable scoped authority and maintenance/session state is needed.',
    'maintenance': 'A real schedule/issue/work order with a valid subject area, assignment and due state is needed.',
    'makerspaces': 'A concrete source/configuration/registry consumer and its exact projection or refusal contract are needed.',
    'notifications': 'A real inbox/broadcast/preference owner and exact channel/source eligibility effect are needed.',
    'operations': 'A concrete report/schedule/dashboard source, scoped actor and exact retained projection are needed.',
    'payments': 'A legitimate charge/subject or finance configuration with the applicable pricing/settlement state is needed.',
    'presence': 'A real presence/session/public-feed subject with its privacy and source state is needed.',
    'procurement': 'A real kind-scoped draft/item/vendor and permitted manager with valid procurement state are needed.',
    'shop': 'A real order/stock/cash subject with valid settlement and event-pickup state is needed.',
}


def identifier(prefix, site):
    digest = hashlib.sha256(json.dumps(site, separators=(',', ':')).encode()).hexdigest()[:16]
    return prefix + '-' + digest


@lru_cache(maxsize=None)
def signature(path, function):
    tree = ast.parse((BACKEND / path).read_text(encoding='utf-8'))
    def definitions(node, prefix=''):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            prefix = prefix + '.' + node.name if prefix else node.name
            yield prefix, node
        for child in ast.iter_child_nodes(node):
            yield from definitions(child, prefix)
    node = next((node for name, node in definitions(tree) if name == function and hasattr(node, 'args')), None)
    return '(' + ast.unparse(node.args) + ')' if node else '<module/class declaration>'


@lru_cache(maxsize=None)
def deployment_lines(path):
    tree = ast.parse((BACKEND / path).read_text(encoding='utf-8'))
    return {node.lineno for node in ast.walk(tree) if isinstance(node, ast.Call)
            and (node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, 'id', ''))
            == 'module_available'}


def gap(site, expression=False):
    path, function = site[:2]
    fact = FACTS.get(path.split('/')[1],
                     'A real scoped subject and a declared exact retained-pipeline effect are needed.')
    if expression:
        from tests.census.expression_reasons_census_D13 import EXPRESSION_REASONS
        fact = EXPRESSION_REASONS[tuple(site)]
    elif site[2] in deployment_lines(path):
        fact = ('This site reads deployment availability, not stored tenant selection. Need a real cold-start '
                'deployment case for this exact module and reader (or its exact always-shipped refusal contract); '
                'tenant uninstall can short-circuit or leave this operand true, so it earns no off-operand credit.')
    if path == 'apps/makerspaces/platform.py' and function in {'module_enabled', 'available_modules'}:
        fact = ('The deployment-availability operand short-circuits when the tenant module is off. '
                'Need a separately booted deployment availability case; a tenant toggle cannot reach that operand off.')
    return {'id': identifier('D13-EXPR' if expression else 'D13-READ', site), 'site': site,
            'missing_fact': fact, 'reader_signature': signature(path, function)}


def write_inventory(path, data):
    """Keep generated data below the file ceiling without discarding any row."""
    lines = ['{']
    for index, (key, value) in enumerate(data.items()):
        suffix = ',' if index < len(data) - 1 else ''
        if isinstance(value, list):
            lines.append(json.dumps(key) + ': [')
            for start in range(0, len(value), 25):
                chunk = value[start:start + 25]
                lines.append(','.join(json.dumps(row, ensure_ascii=False, separators=(',', ':')) for row in chunk)
                             + (',' if start + 25 < len(value) else ''))
            lines.append(']' + suffix)
        else:
            lines.append(json.dumps(key) + ': ' + json.dumps(value) + suffix)
    lines.append('}')
    assert len(lines) < 300, (path.name, 'split the generated inventory before exceeding the ceiling')
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')


def main():
    target = HERE / 'discovery_gaps_census_D13.json'
    previous = json.loads(target.read_text(encoding='utf-8'))  # Re-read before writing.
    sites = sorted((p, f, line, key) for (_, key), rows in gate_sites().items() for p, f, line in rows)
    unknown = sorted(source_reads()[1])
    from tests.census.expression_reasons_census_D13 import EXPRESSION_REASONS
    assert set(EXPRESSION_REASONS) == set(unknown), 'Review new/stale expression reasons before regenerating'
    unproved = [site for site in sites if (site[0], site[1], site[3]) not in READ_PROOFS]
    from tests.census.relocations_census_D13 import ROUND4_RELOCATIONS
    assert all(old not in sites and new in sites for old, new in ROUND4_RELOCATIONS), 'Review source relocations'
    inventory = {'unresolved': unknown, 'read_sites': sites, 'unproved_read_sites': unproved,
                 'gate_links': len(gate_links()), 'relocated_read_sites': list(ROUND4_RELOCATIONS)}
    write_inventory(target, inventory)
    named = {'expressions': [gap(site, True) for site in unknown], 'readers': [gap(site) for site in unproved]}
    named_target = HERE / 'named_gaps_census_D13.json'
    if named_target.exists():
        named_target.read_text(encoding='utf-8')
    write_inventory(named_target, named)
    print(json.dumps({'before': {key: len(previous[key]) for key in ('read_sites', 'unproved_read_sites', 'unresolved')},
                      'after': {key: len(inventory[key]) for key in ('read_sites', 'unproved_read_sites', 'unresolved')},
                      'by_app': dict(sorted(Counter(site[0].split('/')[1] for site in unproved).items()))}, indent=1))


if __name__ == '__main__':
    main()
