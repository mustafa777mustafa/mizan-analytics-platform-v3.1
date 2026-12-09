"""Static AST policy validator preventing unrestricted Python execution."""

import ast

from app.core.interfaces import SandboxPolicyValidator

ALLOWED_ANALYTICS_MODULES = frozenset(
    {
        "collections",
        "datetime",
        "decimal",
        "functools",
        "itertools",
        "json",
        "math",
        "numpy",
        "pandas",
        "re",
        "statistics",
    }
)

FORBIDDEN_MODULES = frozenset(
    {
        "asyncio",
        "builtins",
        "ctypes",
        "ftplib",
        "http",
        "httpx",
        "importlib",
        "io",
        "marshal",
        "multiprocessing",
        "os",
        "pathlib",
        "pickle",
        "pty",
        "requests",
        "resource",
        "shutil",
        "signal",
        "smtplib",
        "socket",
        "sqlite3",
        "ssl",
        "subprocess",
        "sys",
        "tempfile",
        "threading",
        "urllib",
        "webbrowser",
        "xmlrpc",
    }
)

FORBIDDEN_BUILTINS = frozenset(
    {
        "eval",
        "exec",
        "compile",
        "__import__",
        "open",
        "input",
        "breakpoint",
        "getattr",
        "setattr",
        "delattr",
        "globals",
        "locals",
        "vars",
    }
)

FORBIDDEN_DUNDER_ATTRS = frozenset(
    {
        "__class__",
        "__bases__",
        "__subclasses__",
        "__mro__",
        "__globals__",
        "__builtins__",
        "__import__",
        "__code__",
        "__dict__",
        "__closure__",
        "__loader__",
        "__spec__",
        "__getattribute__",
    }
)


class AstSandboxPolicyValidator(SandboxPolicyValidator):
    """Validates LLM-generated or user-assisted Python code via AST inspection."""

    def validate(self, source_code: str) -> tuple[bool, list[str]]:
        if not source_code.strip():
            return False, ["Empty Python source is not permitted"]

        try:
            tree = ast.parse(source_code, mode="exec")
        except SyntaxError as exc:
            return False, [f"SyntaxError at line {exc.lineno}: {exc.msg}"]

        violations: list[str] = []
        for node in ast.walk(tree):
            self._check_node(node, violations)

        return len(violations) == 0, violations

    def _check_node(self, node: ast.AST, violations: list[str]) -> None:
        if isinstance(node, ast.Import):
            for alias in node.names:
                root_pkg = alias.name.split(".")[0]
                if root_pkg in FORBIDDEN_MODULES or root_pkg not in ALLOWED_ANALYTICS_MODULES:
                    violations.append(f"Forbidden module import: '{alias.name}'")
        elif isinstance(node, ast.ImportFrom):
            module_name = node.module or ""
            root_pkg = module_name.split(".")[0]
            if (
                node.level > 0
                or not root_pkg
                or root_pkg in FORBIDDEN_MODULES
                or root_pkg not in ALLOWED_ANALYTICS_MODULES
            ):
                violations.append(f"Forbidden module import-from: '{module_name}'")
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_BUILTINS:
                violations.append(f"Forbidden builtin call: '{node.func.id}'")
        elif isinstance(node, ast.Attribute) and node.attr in FORBIDDEN_DUNDER_ATTRS:
            violations.append(f"Forbidden dunder attribute access: '{node.attr}'")
