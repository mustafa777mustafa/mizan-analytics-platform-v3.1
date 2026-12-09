"""Unit tests for the AST sandbox policy validator seam."""

from app.modules.sandbox_policy.validator import AstSandboxPolicyValidator


def test_allows_safe_analytical_python() -> None:
    validator = AstSandboxPolicyValidator()
    code = (
        "summary = df.groupby('region')['revenue'].agg(['sum', 'mean'])\n"
        "top_rows = summary.sort_values('sum', ascending=False).head(5)\n"
    )
    allowed, violations = validator.validate(code)
    assert allowed is True
    assert violations == []


def test_blocks_forbidden_imports_and_builtins() -> None:
    validator = AstSandboxPolicyValidator()
    code = (
        "import os\n"
        "from subprocess import Popen\n"
        "eval('1 + 1')\n"
        "open('/etc/passwd', 'r')\n"
    )
    allowed, violations = validator.validate(code)
    assert allowed is False
    assert len(violations) == 4


def test_blocks_dunder_escape_and_empty_code() -> None:
    validator = AstSandboxPolicyValidator()

    empty_ok, empty_violations = validator.validate("   ")
    assert empty_ok is False
    assert empty_violations

    dunder_ok, dunder_violations = validator.validate("x = ().__class__.__bases__")
    assert dunder_ok is False
    assert any("__class__" in v for v in dunder_violations)
