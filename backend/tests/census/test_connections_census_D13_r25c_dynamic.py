"""Round 23 (lane C): the `admit_declared` line 96 dynamic read is resolved from source, and the resolver stays closed."""
import ast

from tests.census import r25_c_dynamic_census_D13 as resolver


def test_admit_declared_feature_read_resolves_to_the_programme_features():
    assert resolver.admit_feature_keys() == {'events.mentoring', 'events.volunteering', 'events.mentor_rounds'}


def test_the_feature_commands_are_exactly_the_contributions_and_mentoring_entries():
    commands = resolver.feature_commands()
    assert commands and all(name.startswith(('contributions.', 'mentoring.')) for name in commands)
    assert 'direct' not in commands and resolver._default_command() == 'direct'


def test_sponsor_workflow_only_passes_its_fixed_actions_as_receipt_commands():
    path = resolver.BACKEND / 'apps/events/contributions/sponsor_workflow.py'
    handler = resolver._function(resolver._tree(path), 'save_sponsor')
    action, = [
        node.value for node in ast.walk(handler)
        if isinstance(node, ast.Assign) and any(ast.unparse(target) == 'action' for target in node.targets)
    ]
    assert ast.unparse(action) == (
        "'event.programme.sponsor_deleted' if delete else "
        "'event.programme.sponsor_updated' if sponsor_id else 'event.programme.sponsor_created'"
    )
    call, = [
        node for node in ast.walk(handler)
        if isinstance(node, ast.Call) and resolver._callee(node) == 'execute_command'
    ]
    arguments = {item.arg: ast.unparse(item.value) for item in call.keywords}
    assert arguments['command'] == 'action'
    assert arguments['capability_command'] == "'programme.commands.execute_command'"
    assert 'capability_context' not in arguments
    assert None not in arguments


def test_hook_reaches_the_resolver_through_the_framework_entry():
    from tests.census.dynamic_keys_census_D13 import dynamic_keys
    keys = dynamic_keys('apps/events/services_capability_rules.py', 'admit_declared', 'feature', 'feature', 96)
    assert keys == resolver.admit_feature_keys()


def test_the_value_evaluator_refuses_anything_outside_its_closed_forms():
    role = resolver._role_values()
    parse = lambda text: ast.parse(text, mode='eval').body  # noqa: E731
    assert resolver._value(parse("'events.mentoring'"), None, role) == {'events.mentoring'}
    assert resolver._value(parse("'a' if flag else None"), None, role) == {'a', None}
    assert resolver._value(parse('_feature(role)'), None, role) == role
    for text in ('lookup[role]', 'f"events.{role}"', "'a' + suffix", 'compute()', 'unknown_name'):
        assert resolver._value(parse(text), None, role) is False, text
