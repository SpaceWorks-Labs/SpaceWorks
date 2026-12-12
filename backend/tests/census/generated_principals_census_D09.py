"""D09 reviewed authority projection for non-staff routes (member self, owner-of-object, public).

The staff path proves an RBAC action per route. Routes outside it have no action to read, so their
authority is DERIVED here, on every collection, from the view's own source: its permission_classes, the
handler body (and any `initial`/`get_permissions` it overrides) and the call sites that bind the
authenticated principal to a row. Only the shapes below are reviewed; anything else raises its OWN
SourceGap naming the missing fact, so a later edit that leaves a shape turns the mount red again.

Reviewed shapes (kind):
  staff          IsActiveStaff in permission_classes (the existing RBAC-action projection proves the rest).
  member         exactly IsAuthenticated; the handler passes `request.user` (or an attribute of it) into a
                 call, never reads a subject id out of the client body, never branches on staff/superuser.
  owner_object   `member` plus URL kwargs: some call receives BOTH a URL kwarg and the principal, so the
                 touched row is addressed through the owner, not by id alone.
  public         exactly AllowAny, throttled, and the handler never touches `request.user`.
"""
import ast
import inspect
import textwrap
from dataclasses import dataclass

from tests.census.generated_source_census_D11 import SourceGap

SUBJECT_KEYS = frozenset({"user", "user_id", "owner", "owner_id", "member", "member_id", "account", "account_id",
                          "actor", "actor_id", "created_by", "created_by_id"})
STAFF_NAMES = frozenset({"is_staff", "is_superuser", "can", "require_action", "has_perm"})


@dataclass(frozen=True)
class Principal:
    kind: str
    handler_params: tuple = ()
    binds: tuple = ()


def _fail(operation, reason):
    raise SourceGap(f"{operation.key}: nonstaff authority shape: {reason}")


def _tree(function):
    return ast.parse(textwrap.dedent(inspect.getsource(inspect.unwrap(function))))


def _is_user(node):
    """`request.user` / `self.request.user` (optionally with attribute access on top)."""
    while isinstance(node, ast.Attribute):
        if node.attr == "user" and (isinstance(node.value, ast.Name) and node.value.id == "request"
                                    or isinstance(node.value, ast.Attribute) and node.value.attr == "request"):
            return True
        node = node.value
    return False


def _permissions(operation, cls):
    from apps.admin_api.permissions import IsActiveStaff
    from rest_framework.permissions import AllowAny, IsAuthenticated

    declared = list(getattr(cls, "permission_classes", ()))
    for item in declared:
        if not inspect.isclass(item):
            _fail(operation, f"composed permission {item!r} needs its own projection")
    names = {item for item in declared}
    if IsActiveStaff in names:
        return "staff"
    owned = [name for name in ("get_permissions", "check_permissions", "initial")
             if getattr(cls, name).__module__.startswith("apps.")]
    extra = [name for name in owned if name != "initial"]
    if extra:
        _fail(operation, f"overridden {extra} changes who may call it")
    if "initial" in owned:
        # An app-defined `initial` runs before every handler: admit it only when it is itself owner-bound.
        users, binds, _urls = _scan(operation, cls.initial, skip_params=True)
        if not (users and binds):
            _fail(operation, "overridden initial() never binds request.user, so it changes who may call it")
    if names == {IsAuthenticated}:
        return "member"
    if names == {AllowAny}:
        return "public"
    _fail(operation, "permission_classes " + repr(sorted(item.__name__ for item in names)) + " is not a reviewed set")


def _helper_reads_user(cls, name):
    """The same-class helper that receives `request` must itself read request.user (checked from its source)."""
    helper = getattr(cls, name, None)
    if helper is None:
        return False
    try:
        node = next(i for i in _tree(helper).body if isinstance(i, ast.FunctionDef))
    except (OSError, TypeError, StopIteration):
        return False
    return any(_is_user(sub) for sub in ast.walk(node))


def _scan(operation, function, skip_params=False, cls=None):
    """Facts from one handler: principal uses, staff branching, client-supplied subjects, bound calls."""
    users, binds, urls = 0, [], set()
    tree = _tree(function)
    node = next(item for item in tree.body if isinstance(item, ast.FunctionDef))
    urls = set() if skip_params else {arg.arg for arg in node.args.args[2:]}
    for item in ast.walk(node):
        if _is_user(item):
            users += 1
        if isinstance(item, (ast.Attribute, ast.Name)) and getattr(item, "attr", getattr(item, "id", None)) in STAFF_NAMES:
            _fail(operation, f"{getattr(item, 'attr', getattr(item, 'id', ''))} mixes staff authority into an owner route")
        key = None
        if isinstance(item, ast.Subscript) and isinstance(item.slice, ast.Constant):
            key = item.slice.value
        elif (isinstance(item, ast.Call) and isinstance(item.func, ast.Attribute) and item.func.attr == "get"
              and item.args and isinstance(item.args[0], ast.Constant)):
            key = item.args[0].value
        if key in SUBJECT_KEYS and any(isinstance(sub, ast.Attribute) and sub.attr == "data" for sub in ast.walk(item)):
            _fail(operation, f"client body supplies the subject {key!r}")
        if isinstance(item, ast.Call):
            used = [arg for arg in (*item.args, *(k.value for k in item.keywords)) if _is_user(arg)]
            if not used and isinstance(item.func, ast.Attribute) and isinstance(item.func.value, ast.Name)                     and item.func.value.id == "self":
                # A same-class helper handed the whole request reads request.user itself; execution proves the binding.
                used = [arg for arg in (*item.args, *(k.value for k in item.keywords))
                        if isinstance(arg, ast.Name) and arg.id == "request"
                        and _helper_reads_user(cls, item.func.attr)]
            names = {sub.id for arg in (*item.args, *(k.value for k in item.keywords))
                     for sub in ast.walk(arg) if isinstance(sub, ast.Name)}
            if used:
                binds.append((getattr(item.func, "attr", getattr(item.func, "id", "?")), tuple(sorted(urls & names))))
    return users, tuple(binds), tuple(sorted(urls))


def principal(operation, cls, handler):
    """Return the reviewed Principal for a mount, or raise the SourceGap naming the unmet fact."""
    kind = _permissions(operation, cls)
    if kind == "staff":
        return Principal("staff")
    users, binds, urls = _scan(operation, handler, cls=cls)
    if kind == "public":
        if users:
            _fail(operation, "public route reads request.user")
        if not getattr(cls, "throttle_classes", ()):
            _fail(operation, "public write without a throttle needs its own review")
        return Principal("public", urls)
    if not binds:
        _fail(operation, "the handler never passes request.user into a call, so no row is bound to the principal")
    if urls and not any(bound for _name, bound in binds):
        _fail(operation, "URL kwargs " + repr(urls) + " are never passed together with the principal")
    return Principal("owner_object" if urls else "member", urls, binds)
