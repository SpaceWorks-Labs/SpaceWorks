"""Source-only finite expressions. Unknown inputs never become an empty vocabulary.

An unknown dictionary index enumerates every declared value, conservatively. This
can add obligations; it cannot certify the absence of a switch read.
"""
import ast
from itertools import product


def strings(value):
    if isinstance(value, str):
        return (value,)
    if isinstance(value, tuple):
        result = []
        for item in value:
            choices = strings(item)
            if choices is None:
                return None
            result.extend(choices)
        return tuple(dict.fromkeys(result))
    return None


def union(values):
    result = []
    for value in values:
        choices = strings(value)
        if choices is None:
            return None
        result.extend(choices)
    return tuple(dict.fromkeys(result))


def condition_bindings(node, constants):
    if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.And):
        result = {}
        for condition in node.values:
            result.update(condition_bindings(condition, {**constants, **result}))
        return result
    if (isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.left, ast.Name)
            and isinstance(node.ops[0], (ast.In, ast.Eq))):
        value = literal(node.comparators[0], constants)
        choices = strings(value)
        if choices:
            return {node.left.id: choices}
    return {}


def bind(target, value, bindings):
    if isinstance(target, ast.Name):
        bindings[target.id] = value
    elif isinstance(target, (ast.Tuple, ast.List)) and isinstance(value, tuple):
        if len(target.elts) == len(value):
            for child, item in zip(target.elts, value):
                bind(child, item, bindings)


def iteration_bindings(target, iterable, constants):
    value = literal(iterable, constants)
    if isinstance(target, ast.Name):
        return {target.id: tuple(value) if isinstance(value, dict) else value}
    if not isinstance(target, (ast.Tuple, ast.List)):
        return {}
    # Resolve each column independently: a translated title in another column
    # cannot make a literal module key disappear.
    if isinstance(iterable, (ast.Tuple, ast.List)) and all(
            isinstance(row, (ast.Tuple, ast.List)) and len(row.elts) == len(target.elts) for row in iterable.elts):
        return {name.id: union(literal(row.elts[index], constants) for row in iterable.elts)
                for index, name in enumerate(target.elts) if isinstance(name, ast.Name)}
    if isinstance(value, tuple) and all(isinstance(row, tuple) and len(row) == len(target.elts) for row in value):
        return {name.id: union(row[index] for row in value)
                for index, name in enumerate(target.elts) if isinstance(name, ast.Name)}
    return {name.id: None for name in target.elts if isinstance(name, ast.Name)}


def literal(node, constants):
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else None
    if isinstance(node, (ast.Name, ast.Attribute)):
        return constants.get(ast.unparse(node))
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        items = []
        for item in node.elts:
            value = literal(item.value if isinstance(item, ast.Starred) else item, constants)
            if value is None:
                return None
            items.extend(value if isinstance(item, ast.Starred) else (value,))
        return tuple(items)
    if isinstance(node, ast.Dict):
        result = {}
        for key, item in zip(node.keys, node.values):
            value = literal(item, constants)
            if key is None:
                if not isinstance(value, dict):
                    return None
                result.update(value)
            else:
                name = literal(key, constants)
                if not isinstance(name, str) or value is None:
                    return None
                result[name] = value
        return result
    if isinstance(node, ast.IfExp):
        return union((literal(node.body, constants), literal(node.orelse, constants)))
    if isinstance(node, ast.Subscript):
        table = literal(node.value, constants)
        if isinstance(table, dict):
            index = literal(node.slice, constants)
            if isinstance(index, str):
                return table.get(index)
            return union(table.values())
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = literal(node.left, constants), literal(node.right, constants)
        if isinstance(left, tuple) and isinstance(right, tuple):
            return left + right
        if isinstance(left, str) and isinstance(right, str):
            return left + right
    if isinstance(node, ast.JoinedStr):
        fragments = []
        for child in node.values:
            if isinstance(child, ast.FormattedValue):
                if child.format_spec is not None or child.conversion != -1:
                    return None
                value = literal(child.value, constants)
            else:
                value = literal(child, constants)
            choices = strings(value)
            if choices is None:
                return None
            fragments.append(choices)
        return tuple(dict.fromkeys(''.join(items) for items in product(*fragments)))
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id in {'tuple', 'frozenset', 'set'} and len(node.args) == 1 and not node.keywords):
        value = literal(node.args[0], constants)
        return tuple(value) if isinstance(value, (dict, tuple)) else None
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        value = literal(node.func.value, constants)
        if isinstance(value, dict) and not node.args and not node.keywords:
            if node.func.attr == 'values':
                return tuple(value.values())
            if node.func.attr == 'keys':
                return tuple(value)
            if node.func.attr == 'items':
                return tuple(value.items())
        if node.func.attr == 'get' and isinstance(value, dict) and 1 <= len(node.args) <= 2:
            index = literal(node.args[0], constants)
            default = literal(node.args[1], constants) if len(node.args) == 2 else None
            if isinstance(index, str):
                return value.get(index, default)
            # An omitted fallback is exactly None, never another registered key.
            # An explicit unknown fallback must keep the expression unresolved.
            return union((*value.values(), default)) if len(node.args) == 2 else union(value.values())
    if isinstance(node, ast.DictComp) and len(node.generators) == 1:
        generator = node.generators[0]
        values = literal(generator.iter, constants)
        if generator.ifs or generator.is_async or not isinstance(values, (tuple, dict)):
            return None
        result = {}
        for value in values:
            bindings = dict(constants)
            bind(generator.target, value, bindings)
            key, item = literal(node.key, bindings), literal(node.value, bindings)
            if not isinstance(key, str) or item is None:
                return None
            result[key] = item
        return result
    return None
