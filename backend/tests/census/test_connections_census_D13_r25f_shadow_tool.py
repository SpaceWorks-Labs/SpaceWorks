"""Round 26 (lane f): the flag-parameter guard of `shadow_flags_census_D13` finds exactly what it claims, and no more.

AST only (no database): synthetic sources where each strictness rule is
broken once (the line is not under the flag, another flag, a rebound flag, a non-parameter, a guard with an else, a closure
that takes the flag, a closure defined before the guard). A broken rule must yield NO flag guard, so the line stays
"direct" in `shadow_cycle` and has to run and read its operand while the key is off.
"""
from textwrap import dedent

import pytest

from tests.census import shadow_census_D13 as shadow


def _source(tmp_path, monkeypatch, text):
    monkeypatch.setattr(shadow, 'BACKEND', tmp_path)
    (tmp_path / 'm.py').write_text(dedent(text), encoding='utf-8')
    lines = (tmp_path / 'm.py').read_text(encoding='utf-8').splitlines()
    return {marker: next(i for i, row in enumerate(lines, 1) if marker in row) for marker in ('GUARD', 'TARGET')}


def _check(tmp_path, monkeypatch, text, function='f'):
    marks = _source(tmp_path, monkeypatch, text)
    return marks, shadow.earlier_guards('m.py', function, marks['TARGET'])


def test_r25f_flag_guard_is_followed_when_every_rule_holds(tmp_path, monkeypatch):
    marks, rows = _check(tmp_path, monkeypatch, '''
        def f(space, *, flag=False):
            if flag:
                require_module(space, "mod")  # GUARD
            other()
            if flag:
                require_module(space, "mod")  # TARGET
    ''')
    assert rows == [(marks['GUARD'], 'module', 'mod')]
    assert shadow.flag_guard_lines('m.py', 'f', marks['TARGET']) == {marks['GUARD']}


def test_r25f_the_guard_line_itself_is_never_shadowed(tmp_path, monkeypatch):
    marks, rows = _check(tmp_path, monkeypatch, '''
        def f(space, *, flag=False):
            if flag:
                require_module(space, "mod")  # GUARD
                require_module(space, "mod")  # TARGET
    ''')
    assert shadow.flag_guard_lines('m.py', 'f', marks['GUARD']) == set()


@pytest.mark.parametrize('name,text', [
    ('target not under the flag', '''
        def f(space, *, flag=False):
            if flag:
                require_module(space, "mod")  # GUARD
            require_module(space, "mod")  # TARGET
    '''),
    ('another flag', '''
        def f(space, *, flag=False, other=False):
            if flag:
                require_module(space, "mod")  # GUARD
            if other:
                require_module(space, "mod")  # TARGET
    '''),
    ('flag rebound', '''
        def f(space, *, flag=False):
            if flag:
                require_module(space, "mod")  # GUARD
            flag = check()
            if flag:
                require_module(space, "mod")  # TARGET
    '''),
    ('flag is not a parameter', '''
        def f(space):
            flag = check()
            if flag:
                require_module(space, "mod")  # GUARD
            if flag:
                require_module(space, "mod")  # TARGET
    '''),
    ('guard has an else', '''
        def f(space, *, flag=False):
            if flag:
                require_module(space, "mod")  # GUARD
            else:
                other()
            if flag:
                require_module(space, "mod")  # TARGET
    '''),
    ('guard is not alone in its body', '''
        def f(space, *, flag=False):
            if flag:
                other()
                require_module(space, "mod")  # GUARD
            if flag:
                require_module(space, "mod")  # TARGET
    '''),
    ('guard after the target', '''
        def f(space, *, flag=False):
            if flag:
                require_module(space, "mod")  # TARGET
            if flag:
                require_module(space, "mod")  # GUARD
    '''),
    ('flag tested with not', '''
        def f(space, *, flag=False):
            if not flag:
                require_module(space, "mod")  # GUARD
            if not flag:
                require_module(space, "mod")  # TARGET
    '''),
])
def test_r25f_a_broken_rule_yields_no_flag_guard(tmp_path, monkeypatch, name, text):
    marks, rows = _check(tmp_path, monkeypatch, text)
    assert rows == [], name
    assert shadow.flag_guard_lines('m.py', 'f', marks['TARGET']) == set(), name


def test_r25f_a_closure_is_covered_through_the_statements_before_its_def(tmp_path, monkeypatch):
    marks, rows = _check(tmp_path, monkeypatch, '''
        def f(space, *, flag=False):
            if flag:
                require_module(space, "mod")  # GUARD
            def inner(fresh):
                if flag:
                    require_module(fresh, "mod")  # TARGET
            return inner
    ''', 'f.inner')
    assert rows == [(marks['GUARD'], 'module', 'mod')]


@pytest.mark.parametrize('name,text', [
    ('closure takes the flag itself', '''
        def f(space, *, flag=False):
            if flag:
                require_module(space, "mod")  # GUARD
            def inner(fresh, flag):
                if flag:
                    require_module(fresh, "mod")  # TARGET
            return inner
    '''),
    ('closure defined before the guard', '''
        def f(space, *, flag=False):
            def inner(fresh):
                if flag:
                    require_module(fresh, "mod")  # TARGET
            if flag:
                require_module(space, "mod")  # GUARD
            return inner
    '''),
    ('closure rebinds the flag', '''
        def f(space, *, flag=False):
            if flag:
                require_module(space, "mod")  # GUARD
            def inner(fresh):
                flag = fresh
                if flag:
                    require_module(fresh, "mod")  # TARGET
            return inner
    '''),
])
def test_r25f_a_closure_that_breaks_a_rule_yields_no_flag_guard(tmp_path, monkeypatch, name, text):
    _, rows = _check(tmp_path, monkeypatch, text, 'f.inner')
    assert rows == [], name


def test_r25f_unconditional_guards_are_unchanged(tmp_path, monkeypatch):
    marks, rows = _check(tmp_path, monkeypatch, '''
        def f(space):
            require_module(space, "mod")  # GUARD
            require_module(space, "other")  # TARGET
    ''')
    assert rows == [(marks['GUARD'], 'module', 'mod')]
    assert shadow.flag_guard_lines('m.py', 'f', marks['TARGET']) == set()
