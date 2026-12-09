"""Static AST and FastAPI route-graph boundary guards (SEC-02B-01 & SEC-02B-08)."""

import ast
import re
from collections.abc import Iterable
from pathlib import Path

from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute

from app.core.config import Settings
from app.main import create_app
from app.modules.auth.dependencies import (
    require_authenticated_session,
    require_csrf,
    require_platform_admin,
)
from app.modules.storage.router import (
    require_signed_download_claims,
    require_signed_upload_claims,
)

APP_DIR = Path(__file__).resolve().parents[1] / "app"
PUBLIC_ROUTES_ALLOWLIST = frozenset(
    {
        "/api/v1/health",
        "/api/v1/ready",
        "/api/v1/auth/login",
        "/api/v1/auth/register",
        "/api/v1/auth/refresh",
    }
)
CAPABILITY_SIGNED_STORAGE_ROUTES = {
    "/api/v1/storage/signed-upload": require_signed_upload_claims,
    "/api/v1/storage/signed-download": require_signed_download_claims,
}
VERIFIED_CONTEXT_ISSUER_ALLOWLIST = frozenset(
    {
        "modules/auth/service.py",
    }
)
INTERNAL_CONTEXT_MECHANICS_ALLOWLIST = frozenset(
    {
        "modules/tenants/schemas.py",
        "modules/auth/service.py",
        "db/session.py",
    }
)
GUC_SQL_ALLOWLIST = frozenset(
    {
        "db/engine.py",
        "db/session.py",
        "modules/auth/service.py",
    }
)
_SET_GUC_RE = re.compile(
    r"(set_config\s*\([^)]*app\.current_(tenant|actor)_id"
    r"|set\s+(?:local\s+)?app\.current_(tenant|actor)_id)",
    re.IGNORECASE,
)


def _iter_dependant_callables(dependant: Dependant) -> Iterable[object]:
    if dependant.call is not None:
        yield dependant.call
    for child in dependant.dependencies:
        yield from _iter_dependant_callables(child)


def _collect_api_routes(routes: Iterable[object]) -> list[APIRoute]:
    collected: list[APIRoute] = []
    for route in routes:
        if isinstance(route, APIRoute):
            collected.append(route)
        original_router = getattr(route, "original_router", None)
        if original_router is not None:
            collected.extend(_collect_api_routes(getattr(original_router, "routes", ())))
        elif hasattr(route, "routes") and not isinstance(route, APIRoute):
            collected.extend(_collect_api_routes(route.routes))
    return collected


def test_app_never_bypasses_sealed_tenant_context_or_set_config_ast() -> None:
    """SEC-02B-08: Sealed TenantContext and GUC mutations must stay encapsulated."""
    py_files = sorted(APP_DIR.rglob("*.py"))
    assert py_files, "Expected backend application Python modules"

    violations: list[str] = []
    for path in py_files:
        rel = path.relative_to(APP_DIR).as_posix()
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))

        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    if alias.name == "*":
                        violations.append(f"{rel}: wildcard import from '{node.module}'")
                    if (
                        alias.name == "issue_verified_tenant_context"
                        and rel not in VERIFIED_CONTEXT_ISSUER_ALLOWLIST
                    ):
                        violations.append(f"{rel}: imports issue_verified_tenant_context")
                    if alias.name == "issue_system_tenant_context":
                        violations.append(f"{rel}: imports issue_system_tenant_context")
                    if (
                        alias.name == "_ALLOW_TENANT_CONTEXT_ISSUE"
                        and rel not in INTERNAL_CONTEXT_MECHANICS_ALLOWLIST
                    ):
                        violations.append(f"{rel}: imports _ALLOW_TENANT_CONTEXT_ISSUE")
                    if (
                        alias.name == "TenantBoundSession"
                        and "router" in rel
                    ):
                        violations.append(f"{rel}: routers must not reference TenantBoundSession")
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "app.modules.tenants.schemas" and "router" in rel:
                        # Routers may import DTO schemas, but let's guard attribute calls below.
                        continue
            elif isinstance(node, ast.Call):
                func_name: str | None = None
                if isinstance(node.func, ast.Name):
                    func_name = node.func.id
                elif isinstance(node.func, ast.Attribute):
                    func_name = node.func.attr

                if (
                    func_name == "issue_verified_tenant_context"
                    and rel not in VERIFIED_CONTEXT_ISSUER_ALLOWLIST
                ):
                    violations.append(f"{rel}: calls issue_verified_tenant_context")
                elif func_name == "issue_system_tenant_context":
                    violations.append(f"{rel}: calls issue_system_tenant_context")
                elif (
                    func_name == "TenantContext"
                    and rel not in INTERNAL_CONTEXT_MECHANICS_ALLOWLIST
                ):
                    violations.append(f"{rel}: instantiates TenantContext directly")
                elif (
                    func_name == "TenantBoundSession"
                    and rel not in INTERNAL_CONTEXT_MECHANICS_ALLOWLIST
                ):
                    violations.append(f"{rel}: constructs TenantBoundSession outside seam")
            elif (
                isinstance(node, ast.Attribute)
                and node.attr == "_ALLOW_TENANT_CONTEXT_ISSUE"
                and rel not in INTERNAL_CONTEXT_MECHANICS_ALLOWLIST
            ):
                violations.append(f"{rel}: accesses _ALLOW_TENANT_CONTEXT_ISSUE")

        if rel not in GUC_SQL_ALLOWLIST and _SET_GUC_RE.search(source):
            violations.append(f"{rel}: mutates app.current_tenant_id/actor_id outside seam")

    assert violations == []


def test_fastapi_routes_enforce_auth_csrf_admin_and_workspace_rbac_boundaries() -> None:
    """Inspect all FastAPI APIRoutes across HTTP methods to enforce closed-by-default security."""
    app = create_app(settings=Settings(_env_file=None, app_env="test"))
    api_routes = _collect_api_routes(app.routes)
    assert len(api_routes) >= 10

    for route in api_routes:
        deps = list(_iter_dependant_callables(route.dependant))
        if route.path in CAPABILITY_SIGNED_STORAGE_ROUTES:
            required_cap = CAPABILITY_SIGNED_STORAGE_ROUTES[route.path]
            assert required_cap in deps, (
                f"Signed storage route {route.path} missing capability verifier"
            )
            continue

        if route.path not in PUBLIC_ROUTES_ALLOWLIST:
            assert require_authenticated_session in deps, (
                f"Protected route {route.methods} {route.path} missing authentication dependency"
            )

        mutating_methods = {"POST", "PUT", "PATCH", "DELETE"}
        if (route.methods & mutating_methods) and (route.path not in PUBLIC_ROUTES_ALLOWLIST):
            assert require_csrf in deps, (
                f"Mutating route {route.methods} {route.path} missing require_csrf"
            )

        if route.path.startswith("/api/v1/admin/"):
            assert require_platform_admin in deps, (
                f"Admin route {route.path} missing require_platform_admin"
            )

        path_param_names = {p.name for p in route.dependant.path_params}
        if "workspace_id" in path_param_names or "{workspace_id}" in route.path:
            scopes = [getattr(dep, "_mizan_rbac_scope", None) for dep in deps]
            assert "workspace" in scopes, (
                f"Workspace route {route.path} missing typed require_workspace_roles (SEC-02B-01)"
            )
