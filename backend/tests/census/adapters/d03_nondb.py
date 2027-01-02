"""Non-database `.save()` certificate for D03 (round 4). Re-derived from source on every run.

  non_model_save  `x.save(...)` where every binding of `x` in the function is derived from a third-party imaging /
                  document library (PIL, reportlab, openpyxl, xlsxwriter): an assignment or `with ... as x` whose value
                  chain is rooted at a name the file imports from that library, or at another local proven the same
                  way (depth <= 4). Those objects serialise to a file or buffer; no table row is read or written. A
                  save passing an ORM-only keyword (update_fields, using, force_insert, force_update), a parameter, a
                  rebinding from anything else, or a library name that is not imported from the library refuses.
"""
import ast

LIBS = {"PIL", "reportlab", "openpyxl", "xlsxwriter"}
ORM_KEYWORDS = {"update_fields", "using", "force_insert", "force_update"}


def library_names(owner, tree):
    """Local names the file (module level or inside this function) imports from an allowed library."""
    names = set()
    nodes = [*tree.body, *[n for n in ast.walk(owner) if isinstance(n, (ast.Import, ast.ImportFrom))]]
    for node in nodes:
        if isinstance(node, ast.ImportFrom) and not node.level and (node.module or "").split(".")[0] in LIBS:
            names |= {a.asname or a.name for a in node.names}
        elif isinstance(node, ast.Import):
            names |= {a.asname or a.name.split(".")[0] for a in node.names if a.name.split(".")[0] in LIBS}
    return names


def chain_root(expr):
    while isinstance(expr, (ast.Call, ast.Attribute, ast.Subscript)):
        expr = expr.func if isinstance(expr, ast.Call) else expr.value
    return expr.id if isinstance(expr, ast.Name) else None


def derived(name, owner, parents, libs, depth=0, seen=()):
    if depth > 4 or name in seen:
        return False
    stores = [n for n in ast.walk(owner) if isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, (ast.Store, ast.Del))]
    if not stores:
        return False
    for store in stores:
        holder = parents.get(store)
        if isinstance(holder, ast.Assign) and holder.targets == [store]:
            value = holder.value
        elif isinstance(holder, ast.withitem) and holder.optional_vars is store:
            value = holder.context_expr
        else:
            return False
        root = chain_root(value)
        if root is None or not (root in libs or derived(root, owner, parents, libs, depth + 1, (*seen, name))):
            return False
    return True


def non_model_save(site):
    if site.kind != "save" or not site.receiver.isidentifier() or not isinstance(site.owner, ast.FunctionDef):
        return False
    if any(k.arg is None or k.arg in ORM_KEYWORDS for k in site.node.keywords):
        return False
    root = site.owner
    while root in site.parents:
        root = site.parents[root]
    if not isinstance(root, ast.Module):
        return False
    libs = library_names(site.owner, root)
    args = [a.arg for a in [*site.owner.args.posonlyargs, *site.owner.args.args, *site.owner.args.kwonlyargs]]
    return site.receiver not in args and derived(site.receiver, site.owner, site.parents, libs)
