"""Source-only outbound inventory. Importing this module never imports product clients.

IDs use lexical owner, callee and ordinal, so unrelated line insertions do not churn
the manifest. Lines are retained for actionable diagnostics. Receiver inference is
conservative: ambiguous network-shaped calls are obligations, never silently dropped.
A call this reading leaves unclassified is read once more with `outbound_receivers`
(client from a factory, a parameter or `partial`).
"""
import ast
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from tests.census.outbound_receivers_census_D06 import candidates

BACKEND = Path(__file__).resolve().parents[2]
HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "request", "send", "stream"}
STORAGE_METHODS = {
    "head_object", "get_object", "put_object", "copy_object", "delete_object",
    "delete_objects", "list_objects", "list_objects_v2", "list_object_versions",
    "head_bucket", "get_bucket_versioning", "get_bucket_location", "get_bucket_policy",
    "get_bucket_lifecycle_configuration", "put_bucket_lifecycle_configuration",
    "get_bucket_cors", "put_bucket_cors", "put_bucket_versioning", "create_bucket",
    "create_multipart_upload", "upload_part", "upload_part_copy",
    "complete_multipart_upload", "abort_multipart_upload", "list_multipart_uploads",
    "download_file", "download_fileobj", "upload_file", "upload_fileobj", "paginate", "list_parts",
}
LOCAL_SDK_METHODS = {"generate_presigned_url", "generate_presigned_post", "get_paginator"}
SDK_ROOTS = ("stripe.", "boto3.", "botocore.", "firebase_admin.", "google.auth.")


@dataclass(frozen=True)
class Site:
    path: str
    owner: str
    callee: str
    line: int
    kind: str
    ordinal: int

    @property
    def key(self):
        return f"{self.path}:{self.owner}:{self.callee}#{self.ordinal}"

    @property
    def module(self):
        return self.path.removesuffix(".py").replace("/", ".")


def dotted(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return f"{dotted(node.value)}.{node.attr}"
    if isinstance(node, ast.Call):
        return dotted(node.func) + "()"
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.BoolOp):
        # ast.dump changed empty-list rendering between Python 3.12 and 3.14.
        operator = "or" if isinstance(node.op, ast.Or) else "and"
        return f"bool_{operator}({','.join(dotted(value) for value in node.values)})"
    # Python before 3.14 also writes a call's empty lists; the register holds the short form.
    return ast.dump(node, include_attributes=False).replace(", args=[]", "").replace(", keywords=[]", "")


class Inventory(ast.NodeVisitor):
    def __init__(self, path, tree):
        self.path, self.tree = path, tree
        self.aliases, self.stack, self.sites = {}, [], []
        self.methods = {}  # name -> the method it was bound to: `create = sdk.v1.sessions.create`
        self.ordinals = Counter()
        self.unclassified = []
        # Imports may be lazy inside a function. Discover them before calls.
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.aliases[alias.asname or alias.name.split(".")[0]] = (
                        alias.name if alias.asname else alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    self.aliases[alias.asname or alias.name] = f"{node.module}.{alias.name}"

    def resolved(self, node):
        if isinstance(node, ast.IfExp):
            return self.resolved(node.body) + "|" + self.resolved(node.orelse)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "getattr":
            if len(node.args) >= 2:
                return self.resolved(node.args[0]) + "." + dotted(node.args[1])
        value = dotted(node)
        root, sep, rest = value.partition(".")
        return self.aliases.get(root, root) + (sep + rest if sep else "")

    def visit_Assign(self, node):
        value = self.resolved(node.value)
        for target in node.targets:
            if isinstance(target, ast.Name) and (target.id not in value.split(".") or (
                    ".v1." in value and value.rsplit(".", 1)[-1] == target.id)):
                self.aliases[target.id] = value
                if isinstance(node.value, ast.Attribute):
                    self.methods[target.id] = value
        self.generic_visit(node)

    def visit_AnnAssign(self, node):
        if node.value is not None and isinstance(node.target, ast.Name):
            self.aliases[node.target.id] = self.resolved(node.value)
        self.generic_visit(node)

    def visit_With(self, node):
        for item in node.items:
            if isinstance(item.optional_vars, ast.Name):
                self.aliases[item.optional_vars.id] = self.resolved(item.context_expr)
        self.generic_visit(node)

    visit_AsyncWith = visit_With

    def _scope(self, node):
        previous = self.aliases.copy()
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()
        self.aliases = previous

    visit_FunctionDef = _scope
    visit_AsyncFunctionDef = _scope
    visit_ClassDef = _scope

    def visit_Call(self, node):
        callee = self.resolved(node.func)
        method = node.func.attr if isinstance(node.func, ast.Attribute) else ""
        bound = isinstance(node.func, ast.Name) and self.methods.get(node.func.id) == callee
        if not method and (bound or callee.startswith(("requests.", "httpx.", "stripe.", "boto3.", "smtplib."))):
            method = callee.rsplit(".", 1)[-1]
        kind = self.classify(callee, method)
        if not kind:  # deliberate exclusions below are not "unclassified"
            self.unclassified.append((node, tuple(self.stack), method, callee))
        if kind == "mail" and self._console_mail(node):
            kind = None
        if (self.path, self.stack, callee) == (
                "apps/tenant_migration/http_tenant_authority.py", ["_category_edit"], "view.get_object"
        ) and not node.args and not node.keywords:
            # This registered pre-admission callback invokes DRF's category lookup.
            kind = None
        if kind:
            owner = ".".join(self.stack) or "<module>"
            key = (owner, callee)
            self.ordinals[key] += 1
            ordinal = self.ordinals[key]
            # 1290 sweep: keep the scoped refusal read in the exact inventory; backend/apps/tenant_migration/locked_request.py:63
            if (self.path == "apps/tenant_migration/locked_request.py"
                    and key == ("_check_target_authority", "view.get_object") and ordinal == 1
                    and not node.args and not node.keywords):
                kind = "internal_read"
            # 2423 renewal: ModelAdmin.get_object is a database read; apps/payments/admin.py:_release_closed_pages
            if (self.path == "apps/payments/admin.py"
                    and key == ("_release_closed_pages", "model_admin.get_object") and ordinal == 1):
                kind = "internal_read"
            self.sites.append(Site(self.path, owner, callee, node.lineno, kind, ordinal))
        self.generic_visit(node)

    def add_inferred(self):
        """Calls whose client the call site does not name. Runs last, so earlier ordinals never move."""
        found = candidates(self.tree, self.path)
        for node, stack, method, spelled in self.unclassified:
            for callee in reversed(found.get(id(node), [])):
                partial = spelled == "functools.partial"
                # A client function handed in as an argument is called by the parameter's bare name.
                handed = "." not in spelled and callee.startswith(("requests.", "httpx.", "urllib.request."))
                # Else only a client that some call built (or a partial): a plain function of ours is not one.
                if callee == spelled or "?" in callee or callee.startswith("apps.") \
                        or not (handed or partial or "()" in callee):
                    continue
                kind = self.classify(callee, callee.rpartition(".")[2] if partial or handed else method)
                if kind:
                    owner = ".".join(stack) or "<module>"
                    self.ordinals[owner, callee] += 1
                    self.sites.append(Site(self.path, owner, callee, node.lineno, kind, self.ordinals[owner, callee]))
                    if not handed:  # a handed-in function: each one passed is its own call
                        break

    def _console_mail(self, node):
        receiver = node.func.value if isinstance(node.func, ast.Attribute) else None
        if not isinstance(receiver, ast.Call) or self.resolved(receiver.func) != "django.core.mail.EmailMessage":
            return False
        return any(keyword.arg == "connection" and isinstance(keyword.value, ast.Call)
                   and self.resolved(keyword.value.func) == "django.core.mail.backends.console.EmailBackend"
                   for keyword in receiver.keywords)

    def classify(self, callee, method):
        # Framework object lookup and PDF indirect-reference dereferencing are local.
        if callee == "self.list_parts":  # our own method; the SDK call is inside it
            return None
        if method == "get_object" and (callee in {"self.get_object", "super().get_object", "node.get_object"}
                                       or "document" in callee):
            return None
        # Calls to our wrappers are represented by their underlying SDK call sites.
        if callee.startswith(("apps.", "None.")) and "()" not in callee and method in STORAGE_METHODS:
            return None
        if method in LOCAL_SDK_METHODS:
            return "local_sdk"
        if method in STORAGE_METHODS:
            return "storage"
        if (".v1." in callee or ".v2." in callee or ".oauth." in callee
                or callee.startswith("stripe.")) and method in {
                "create", "retrieve", "list", "update", "delete", "expire", "cancel", "capture",
                "token", "deauthorize"}:
            return "stripe"
        if method in {"generate_data_key", "encrypt", "decrypt"} and "_client()" in callee:
            return "kms"
        if callee.endswith(".send_messages") or callee.endswith(".send_mail") or callee.endswith(".send_mass_mail"):
            return "mail"
        if method in {"sendmail", "send_message", "docmd"} and "smtp" in callee.lower():
            return "smtp"
        if method == "send" and ("message" in callee.lower() or "mail" in callee.lower()):
            return "mail"
        if callee.endswith("urlopen") or "build_opener" in callee and callee.endswith(".open"):
            return "urllib"
        if callee.endswith(".send") and "outbound_http" in callee:
            return "pinned_http"
        receiver = callee.rpartition(".")[0]
        response_receiver = any(f".{verb}()" in receiver for verb in HTTP_METHODS)
        if callee.startswith(("requests.", "httpx.")) and not response_receiver and (
                method in HTTP_METHODS or callee == "requests.method"):
            return "http"
        if method == "request" and any(x in callee for x in (
                "Connection", "_Pinned", "HTTPS", "HTTP", "connection", "client", "kind()")):
            return "http_connection"
        if method in {"send_email", "send_raw_email", "publish", "send_each", "send_multicast"} and (
                any(root in callee for root in SDK_ROOTS) or "client" in callee):
            return "sdk"
        if method == "fetch_data" and "jwt" in callee:
            return "jwks"
        return None


def scan_source(path, source):
    visitor = Inventory(path, ast.parse(source, filename=path))
    visitor.visit(visitor.tree)
    visitor.add_inferred()
    return tuple(visitor.sites)


@lru_cache(maxsize=1)
def inventory():
    sites = []
    for root in (BACKEND / "apps", BACKEND / "config"):
        for path in sorted(root.rglob("*.py")):
            if "migrations" not in path.parts and "__pycache__" not in path.parts:
                sites.extend(scan_source(path.relative_to(BACKEND).as_posix(), path.read_text(encoding="utf-8-sig")))
    return tuple(sorted(sites, key=lambda site: site.key))
