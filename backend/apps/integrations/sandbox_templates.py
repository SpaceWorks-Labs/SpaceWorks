"""The restricted engine for space-written message templates (decision 2192).

A makerspace's staff type these templates, so they are untrusted code run inside the shared web and
worker processes. Four rules, all enforced here:

* only the tags and filters in ``_library`` exist, so ``lorem``, ``load``, ``include``, ``debug``,
  ``widthratio``, ``center`` and every other builtin is a syntax error that names it;
* values are plain data: a dotted name reads data and never calls a method;
* the source size, the loop and node count, the text produced and the text filtered are capped,
  and each cap is checked while rendering, before the work is done;
* there is no loader. The one shipped wrapper (``email/base.html``) is matched literally, its body
  is rendered here, and the trusted base is put around the result.

Built-in default templates are our own code and keep using the default Django engine.
"""
import contextvars
import functools
import re
import uuid
from collections.abc import Mapping
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from types import SimpleNamespace

from django.template import Context, Engine, Library, Template, TemplateSyntaxError
from django.template import defaultfilters, defaulttags
from django.template.base import (
    BaseContext, Lexer, Parser, TextNode, Variable, VariableDoesNotExist, VariableNode,
)
from django.utils.functional import Promise
from django.utils.safestring import SafeData, mark_safe
from django.utils.translation import gettext

MAX_SOURCE_CHARS = 200_000
MAX_OUTPUT_CHARS = 1_000_000
MAX_STEPS = 20_000
MAX_FILTER_CHARS = 2_000_000
MAX_DATE_FORMAT_CHARS = 64

TAGS = ("if", "for", "with", "comment", "firstof")
FILTERS = (
    "default", "default_if_none", "lower", "upper", "title", "capfirst", "date", "time",
    "truncatechars", "truncatewords", "length", "yesno", "pluralize", "linebreaks",
    "linebreaksbr", "escape",
)
_DATE_ATTRIBUTES = frozenset({"year", "month", "day", "hour", "minute", "second"})
_WRAPPER = re.compile(
    r"^\s*\{%\s*extends\s+([\"'])email/base\.html\1\s*%\}\s*\{%\s*block\s+body\s*%\}"
    r"(.*)\{%\s*endblock(?:\s+body)?\s*%\}\s*$",
    re.DOTALL,
)


class _Budget:
    def __init__(self):
        self.steps = self.output = self.filtered = 0
        self.exceeded = False

    def charge(self, *, steps=0, output=0, filtered=0):
        self.steps += steps
        self.output += output
        self.filtered += filtered
        if (self.exceeded or self.steps > MAX_STEPS or self.output > MAX_OUTPUT_CHARS
                or self.filtered > MAX_FILTER_CHARS):
            self.exceeded = True
            raise _over_budget()


def _over_budget():
    return TemplateSyntaxError(gettext("This template does too much work or produces too much text."))


_budget = contextvars.ContextVar("sandbox_template_budget")


class _Data:
    """A context object holding data only: no methods, nothing printed."""

    def __init__(self, values):
        self.__dict__.update(values)

    def __str__(self):
        return ""

    __repr__ = __str__


def _plain(value):
    if value is None or isinstance(value, (SafeData, bool)):
        return value
    if isinstance(value, Promise):
        return str(value)
    if isinstance(value, str):
        return str.__str__(value)
    if isinstance(value, (int, float, Decimal, date, datetime, time, timedelta)):
        return value
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if isinstance(value, (Mapping, SimpleNamespace)):
        items = value if isinstance(value, Mapping) else vars(value)
        return _Data({key: _plain(item) for key, item in items.items()
                      if isinstance(key, str) and not key.startswith("_")})
    return None  # anything else (a model, a service) is not data and is not exposed


class _DataVariable(Variable):
    """``a.b.c`` over plain data. Django's own lookup calls methods (``x.encode.hex``); this never does."""

    def _resolve_lookup(self, context):
        current = context
        for bit in self.lookups:
            try:
                if isinstance(current, (BaseContext, dict)):
                    current = current[bit]
                elif isinstance(current, _Data):
                    current = current.__dict__[bit]
                elif isinstance(current, (list, str)):
                    current = current[int(bit)]
                elif isinstance(current, date) and bit in _DATE_ATTRIBUTES:
                    current = getattr(current, bit)
                else:
                    raise KeyError(bit)
            except (KeyError, IndexError, ValueError, AttributeError):
                raise VariableDoesNotExist("Failed lookup for key [%s]", (bit,)) from None
        return current


def _restrict(value):
    """The same variable with the data-only lookup; constants are returned as they are."""
    return _DataVariable(value.var) if isinstance(value, Variable) else value


class _SandboxParser(Parser):
    def compile_filter(self, token):
        expression = super().compile_filter(token)
        expression.var = _restrict(expression.var)
        expression.filters = [
            (function, [(lookup, _restrict(argument) if lookup else argument)
                        for lookup, argument in arguments])
            for function, arguments in expression.filters
        ]
        return expression

    def extend_nodelist(self, nodelist, node, token):
        super().extend_nodelist(nodelist, node, token)
        render = node.render_annotated
        # Only leaves produce text; if/for/with just join what their leaves returned.
        leaf = isinstance(node, (TextNode, VariableNode, defaulttags.FirstOfNode))

        def charged(context):
            budget = _budget.get()
            budget.charge(steps=1)
            output = render(context)
            if leaf:
                budget.charge(output=len(output))
            return output

        node.render_annotated = charged


class _CountedSequence:
    """Charges every iteration of a ``{% for %}`` before the loop starts."""

    def __init__(self, expression):
        self.expression = expression

    def resolve(self, context, ignore_failures=False):
        values = self.expression.resolve(context, ignore_failures)
        if hasattr(values, "__len__"):
            _budget.get().charge(steps=len(values))
        return values


def _for(parser, token):
    node = defaulttags.do_for(parser, token)
    node.sequence = _CountedSequence(node.sequence)
    return node


def _size(value):
    return len(value) if isinstance(value, (str, list)) else 1


def _bounded(name, function):
    @functools.wraps(function)  # keeps is_safe / needs_autoescape / expects_localtime
    def wrapper(value, *args, **kwargs):
        if name in ("date", "time") and args and len(str(args[0])) > MAX_DATE_FORMAT_CHARS:
            raise TemplateSyntaxError(gettext("A date format is too long."))
        _budget.get().charge(filtered=_size(value) + sum(_size(arg) for arg in args))
        return function(value, *args, **kwargs)

    return wrapper


def _library():
    library = Library()
    for name in TAGS:
        library.tag(name, _for if name == "for" else defaulttags.register.tags[name])
    for name in FILTERS:
        library.filter(name, _bounded(name, defaultfilters.register.filters[name]))
    return library


_LIBRARY = _library()
_ENGINE = Engine(loaders=[], libraries={}, debug=False)


class _SandboxTemplate(Template):
    def compile_nodelist(self):
        return _SandboxParser(Lexer(self.source).tokenize(), {}, [_LIBRARY], self.origin).parse()


def render_tenant(source, context, *, autoescape=False, use_tz=None):
    """Render one space-written string. Raises ``TemplateSyntaxError`` for anything refused."""
    source = source or ""
    if len(source) > MAX_SOURCE_CHARS:
        raise TemplateSyntaxError(gettext("This template is too long."))
    wrapper = _WRAPPER.match(source)
    if wrapper:
        source = wrapper.group(2)
    budget = _Budget()
    token = _budget.set(budget)
    try:
        data = {key: _plain(value) for key, value in context.items()}
        output = _SandboxTemplate(source, engine=_ENGINE).render(
            Context(data, autoescape=autoescape, use_tz=use_tz))
    finally:
        _budget.reset(token)
    # ``{% if %}`` swallows errors raised inside its condition, so ask the budget itself.
    if budget.exceeded:
        raise _over_budget()
    if wrapper:
        return Template(
            '{% extends "email/base.html" %}{% block body %}{{ sandbox_body }}{% endblock %}'
        ).render(Context({"sandbox_body": mark_safe(output)}))
    return output
