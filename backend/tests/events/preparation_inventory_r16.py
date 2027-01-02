"""Static call inventory, including aliases, re-export barrels and decorators.

No Django import or URL crawl: this guard reads only the event source tree.
Unknown dynamic calls are deliberately represented by their provider seam.
"""
import ast
from pathlib import Path
from apps.encryption.registry import ALL_FIELDS

EVENTS = Path(__file__).resolve().parents[2] / "apps" / "events"
PRIVATE_FIELDS = frozenset(item.field_name for item in ALL_FIELDS if item.model_label.startswith("events."))
ROOTS = frozenset({
    "apps.encryption.mappers.ScopedPiiModelMixin.__getattribute__",
    "apps.encryption.preparation.prepare_tenants",
    "apps.encryption.tenant_preparation.prepare_tenant_key",
    "apps.encryption.services.get_or_create_active_dek",
    "apps.encryption.account_services.prepare_account_key",
    "apps.accounts.saved_details.intents.prepare_saved_detail_intent",
    "apps.accounts.saved_details.resume_copy.prepare_saved_resume_selection",
    "apps.events.credentials.crypto.prepare",
    # prepare_scope implicitly decrypts registration name/email/phone attributes.
    "apps.events.certificates.print_boundary.prepare_scope",
    # These ordinary mapped-attribute/credential projections can load cold keys.
    "apps.events.checkin_roster.minimum_roster",
    "apps.events.badge_desk.rows",
    "apps.events.orders_claims.require_claimant",
    "apps.events.transfers.require_recipient",
})
PRIVATE_ROOTS = ROOTS | frozenset({
    "apps.encryption.crypto.decrypt",
    "apps.encryption.crypto.decrypt_with_key_loader",
    "apps.encryption.services.get_dek",
    "apps.encryption.services.unwrap_dek",
    "apps.encryption.preparation.prepared_keys",
    "apps.events.answer_derivations.crypto.decrypt_source",
    "apps.events.answer_derivations.crypto.prepared_key",
    "apps.events.credentials.preparation.prepare_event_credentials",
})


def dotted(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = dotted(node.value)
        return parent + "." + node.attr if parent else ""
    return ""


def inventory(extra_sources=None, *, sites=False, complete=False):
    functions, aliases, classes = {}, {}, set()
    call_sites = []
    for path in sorted(EVENTS.rglob("*.py")):
        if "migrations" in path.parts:
            continue
        relative = path.relative_to(EVENTS).with_suffix("")
        module = "apps.events." + ".".join(relative.parts)
        if module.endswith(".__init__"):
            module = module.removesuffix(".__init__")
        text = (extra_sources or {}).get(path.relative_to(EVENTS).as_posix(), path.read_text(encoding="utf-8-sig"))
        tree = ast.parse(text)
        package = module if path.name == "__init__.py" else module.rsplit(".", 1)[0]
        imports = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                base = (package.split(".")[:len(package.split(".")) - node.level + 1]
                        if node.level else [])
                prefix = ".".join([*base, *([node.module] if node.module else [])])
                for item in node.names:
                    imports[item.asname or item.name] = prefix + "." + item.name
            elif isinstance(node, ast.Import):
                for item in node.names:
                    imports[item.asname or item.name.split(".")[0]] = item.name if item.asname else item.name.split(".")[0]
        aliases.update({module + "." + name: target for name, target in imports.items()})

        def visit(nodes, prefix=module):
            for node in nodes:
                if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    name = prefix + "." + node.name
                    if isinstance(node, ast.ClassDef):
                        classes.add(name)
                    else:
                        functions[name] = (node, module, imports)
                    visit(node.body, name)
        visit(tree.body)

    def resolve(name):
        seen = set()
        while name not in seen:
            seen.add(name)
            replaced = name
            parts = name.split(".")
            for size in range(len(parts), 0, -1):
                prefix = ".".join(parts[:size])
                if prefix in aliases:
                    replaced = aliases[prefix] + name[len(prefix):]
                    break
            if replaced == name:
                break
            name = replaced
        return name

    graph = {}
    for name, (node, module, imports) in functions.items():
        calls = set()
        # Include closures: the factory returns them to the command's caller.
        for child in ast.walk(node):
            if isinstance(child, ast.Attribute) and isinstance(child.ctx, ast.Load) and (
                    child.attr in (PRIVATE_FIELDS if complete else {"to_email", "attendee_email"})
                    or module in {"apps.events.checkin_roster", "apps.events.badge_desk"}
                    and child.attr in {"name", "email", "phone", "printed_name"}):
                target = "apps.encryption.mappers.ScopedPiiModelMixin.__getattribute__"
                calls.add(target)
                site = ast.copy_location(ast.Call(func=ast.Name(id="implicit_pii_read", ctx=ast.Load()),
                                                  args=[], keywords=[]), child)
                call_sites.append((name, module, node, site, {target}))
            if not isinstance(child, ast.Call):
                continue
            found = set()
            if complete and dotted(child.func) == "getattr" and len(child.args) >= 2 and (
                    not isinstance(child.args[1], ast.Constant) or child.args[1].value in PRIVATE_FIELDS):
                found.add("apps.encryption.mappers.ScopedPiiModelMixin.__getattribute__")
            value = dotted(child.func)
            if value:
                first, *tail = value.split(".")
                target = imports.get(first, module + "." + first)
                if first == "self":
                    enclosing = [cls for cls in classes if name.startswith(cls + ".")]
                    if enclosing:
                        target = max(enclosing, key=len)
                found.add(resolve(".".join([target, *tail])))
            rendered = ast.unparse(child.func)
            if module.startswith("apps.events.submissions.") and rendered.endswith(".locked"):
                found.add("apps.events.submissions.boundary_runtime.ProgrammeBoundary.locked")
            if "saved_resume_provider.prepare" in rendered or rendered == "provider.prepare" and "asset_jobs" in module:
                found.add("apps.events.contracts.saved_resume_registration.SavedResumeProvider.prepare")
            if rendered.endswith(".forms.prepare"):
                found.add("apps.events.programme.prepared_forms.prepare")
            if value == "self.preflight" and "ProgrammeBoundary" in name:
                found.add("apps.events.submissions.boundary_runtime.ProgrammeBoundary.preflight")
            calls.update(found)
            call_sites.append((name, module, node, child, found))
        for decorator in node.decorator_list:
            value = dotted(decorator.func if isinstance(decorator, ast.Call) else decorator)
            if value:
                first, *tail = value.split(".")
                calls.add(resolve(".".join([imports.get(first, module + "." + first), *tail])))
        graph[name] = calls
    prepared = set(PRIVATE_ROOTS if complete else ROOTS)
    while True:
        added = {name for name, calls in graph.items() if calls & prepared}
        if added <= prepared:
            break
        prepared.update(added)
    if sites:
        return [(name, module, node, child, tuple(sorted(found & prepared)))
                for name, module, node, child, found in call_sites if found & prepared]
    return {name.removeprefix("apps.events."): tuple(sorted(
        call.removeprefix("apps.events.") for call in calls & prepared))
        for name, calls in sorted(graph.items()) if calls & prepared}


def source(relative, function):
    tree = ast.parse((EVENTS / relative).read_text(encoding="utf-8-sig"))
    return next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == function)


def call_line(node, name):
    return min(child.lineno for child in ast.walk(node)
        if isinstance(child, ast.Call) and (
            child.func.attr if isinstance(child.func, ast.Attribute) else dotted(child.func)) == name)


# Enumerated from source on every guard run, including aliases and local imports.
COMMAND_BOUNDARIES = {
    "apps.events.services_write_boundary.write_boundary": "command",
    "apps.events.services_write_boundary.read_boundary": "command",
    "apps.events.orders_attendees._buyer_boundary": "command",
    "apps.events.credentials.boundary.event_command": "command",
    "apps.events.judging.boundary.mutation": "capability_command",
    "apps.events.contributions.commands.run": "capability_command",
    "apps.events.hackathons.admission_transactions.command": "capability_command",
    "apps.events.programme.commands.execute_command": "capability_command",
    "apps.events.services_capabilities.admit_capabilities": "positional",
}


def boundary_declarations(extra_sources=None):
    sources = {path.relative_to(EVENTS).as_posix(): path.read_text(encoding="utf-8-sig")
               for path in EVENTS.rglob("*.py") if "migrations" not in path.parts}
    sources.update(extra_sources or {})
    for relative, text in sorted(sources.items()):
        module = "apps.events." + relative.removesuffix(".py").replace("/", ".")
        package = module.rsplit(".", 1)[0]
        tree, imports = ast.parse(text), {}
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom):
                continue
            parts = package.split(".")[:len(package.split(".")) - node.level + 1] if node.level else []
            prefix = ".".join([*parts, *([node.module] if node.module else [])])
            imports.update({item.asname or item.name: prefix + "." + item.name for item in node.names})
        def resolve(node):
            name = dotted(node)
            first, *tail = name.split(".")
            return ".".join([imports.get(first, module + "." + first), *tail])
        def visit(node, function=None):
            if isinstance(node, ast.FunctionDef):
                function = node.name
                for decorator in node.decorator_list:
                    target = decorator.func if isinstance(decorator, ast.Call) else decorator
                    if resolve(target) == "apps.events.services_write_boundary.event_write":
                        key = module.removeprefix("apps.events.") + "." + function
                        yield relative, function, "decorator", ast.Constant(key), node.lineno
            if isinstance(node, ast.Call):
                boundary = resolve(node.func)
                if boundary in COMMAND_BOUNDARIES:
                    keyword = COMMAND_BOUNDARIES[boundary]
                    value = (node.args[1] if len(node.args) > 1 else None) if keyword == "positional" else next(
                        (item.value for item in node.keywords if item.arg == keyword), None)
                    yield relative, function, boundary, value, node.lineno
            for child in ast.iter_child_nodes(node):
                yield from visit(child, function)
        yield from visit(tree)


def preparation_admission_failures(declared, extra_sources=None):
    """Check each call site, including two preparations using the same command key.

    A preparing command either delegates to an authorizing boundary at that site,
    or must already have entered its own admission. Closures are evaluated in
    their own function; their textual position is not their execution position.
    """
    declarations = list(boundary_declarations(extra_sources))
    graph = inventory(extra_sources)
    protected = {key.removeprefix("apps.events.") for key in COMMAND_BOUNDARIES
                 if not key.endswith("admit_capabilities")}
    protected.update(path.removesuffix(".py").replace("/", ".") + "." + function
        for path, function, boundary, value, line in declarations
        if boundary.endswith("admit_capabilities"))
    # A helper may delegate all preparation to an admitted engine. Its engine's
    # individual sites are checked below; raw key helpers cannot close this chain.
    while True:
        delegated = {name for name, calls in graph.items() if calls and set(calls) <= protected}
        if delegated <= protected:
            break
        protected.update(delegated)
    failures = []
    for name, module, node, call, targets in inventory(extra_sources, sites=True):
        key = name.removeprefix("apps.events.")
        if key == "services_write_boundary.write_boundary":
            key = "direct"
        if key not in declared or call.lineno < node.lineno:
            continue  # Helpers' callers remain closed by the exact call-graph census.
        nested = [child for child in ast.walk(node) if isinstance(child, ast.FunctionDef)
                  and child is not node and child.lineno <= call.lineno <= child.end_lineno]
        if nested or all(target.removeprefix("apps.events.") in protected for target in targets):
            continue
        relative = module.removeprefix("apps.events.").replace(".", "/") + ".py"
        text = (extra_sources or {}).get(relative, (EVENTS / relative).read_text(encoding="utf-8-sig"))
        tree = ast.parse(text)
        positions = []
        for path, function, boundary, value, line in declarations:
            if (path, function) != (relative, node.name):
                continue
            if isinstance(value, ast.Constant) and value.value != key:
                continue
            if boundary == "decorator":
                positions.append((line, -1))
            else:
                positions.extend((child.lineno, child.col_offset) for child in ast.walk(tree)
                    if isinstance(child, ast.Call) and child.lineno == line
                    and dotted(child.func).split(".")[-1] == boundary.split(".")[-1])
        if not any(position < (call.lineno, call.col_offset) for position in positions):
            failures.append((relative, node.name, dotted(call.func), call.lineno, call.col_offset,
                             "missing preceding admission", key))
    from tests.events.test_authority_structure_r35_cx11a import authority_admission_failures
    failures.extend(authority_admission_failures(declared, extra_sources))
    return sorted(failures)
