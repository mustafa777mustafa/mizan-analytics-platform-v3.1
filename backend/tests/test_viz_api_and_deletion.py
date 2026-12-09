"""Live PG16 tests: native chart API, saved charts, and RBAC/tenant-safe deletion with audit."""

from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import ROOT_ENV_FILE, Settings
from app.db.engine import create_db_engine, create_session_factory
from app.db.session import tenant_scoped_transaction
from app.main import create_app
from app.modules.auth.security import PasswordHasher
from app.modules.tenants.repository import TenantWorkspaceRepository
from app.modules.tenants.schemas import MembershipCreate, issue_verified_tenant_context

PASSWORD = "StrongMizanPass!2026"


def _settings(tmp_path: Path) -> Settings:
    base = Settings(_env_file=ROOT_ENV_FILE if ROOT_ENV_FILE.exists() else None)
    if not base.database_url or not base.migrator_database_url:
        pytest.skip("DATABASE_URL / MIGRATOR_DATABASE_URL not configured")
    return Settings(
        _env_file=None,
        app_env="test",
        database_url=base.database_url,
        migrator_database_url=base.migrator_database_url,
        app_db_user=base.app_db_user,
        db_pool_size=2,
        db_max_overflow=0,
        storage_backend="local",
        local_storage_dir=str(tmp_path / "storage"),
        local_storage_signing_key="viz-engine-test-signing-key-123!",
        sandbox_work_dir=str(tmp_path / "sandbox"),
        llm_provider="none",
        auth_rate_limit_max_attempts=50,
    )


def _register(client: TestClient, email: str, org: str) -> tuple[dict, str]:
    res = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": PASSWORD,
            "full_name": "Viz User",
            "organization_name": org,
        },
    )
    assert res.status_code == 201, res.text
    return res.json(), client.cookies.get("mizan_csrf") or res.json()["csrf_token"]


def _login(client: TestClient, email: str) -> str:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert res.status_code == 200, res.text
    return client.cookies.get("mizan_csrf") or ""


def _provision(
    mig_factory, *, tenant_id: UUID, workspace_id: UUID, owner_id: UUID, email: str, role: str
) -> None:
    pw_hash = PasswordHasher().hash_password(PASSWORD)
    with mig_factory() as db, db.begin():
        user_id = db.execute(
            text(
                "INSERT INTO users (email, password_hash, full_name, status) "
                "VALUES (:e, :p, :n, 'active') RETURNING id"
            ),
            {"e": email, "p": pw_hash, "n": f"{role} member"},
        ).scalar_one()
    ctx = issue_verified_tenant_context(
        tenant_id=tenant_id, user_id=owner_id, role="workspace_admin"
    )
    with tenant_scoped_transaction(mig_factory, ctx) as bound:
        TenantWorkspaceRepository().add_membership(
            bound,
            MembershipCreate(workspace_id=workspace_id, user_id=user_id, role=role),  # type: ignore[arg-type]
        )


def _upload(client: TestClient, csrf: str, project_id: str, payload: bytes) -> str:
    init = client.post(
        f"/api/v1/projects/{project_id}/datasets/uploads/init",
        json={
            "name": "Viz Sales",
            "source_type": "csv",
            "original_filename": "viz_sales.csv",
            "content_type": "text/csv",
            "byte_size": len(payload),
        },
        headers={"X-CSRF-Token": csrf},
    ).json()
    assert (
        client.put(
            init["upload_url"], content=payload, headers=init["required_headers"]
        ).status_code
        == 200
    )
    done = client.post(
        f"/api/v1/datasets/{init['dataset_id']}/uploads/{init['upload_id']}/complete",
        json={},
        headers={"X-CSRF-Token": csrf},
    )
    assert done.status_code == 200, done.text
    return init["dataset_id"]


def _audit_actions(mig_factory, resource_id: str) -> list[str]:
    with mig_factory() as db:
        return list(
            db.execute(
                text(
                    "SELECT action FROM audit_records WHERE resource_id = :rid ORDER BY created_at"
                ),
                {"rid": resource_id},
            ).scalars()
        )


def _app_role_can_delete_dashboards(mig_factory, app_user: str | None) -> bool:
    with mig_factory() as db:
        return bool(
            db.execute(
                text("SELECT has_table_privilege(:r, 'dashboards', 'DELETE')"),
                {"r": app_user or "mizan_app"},
            ).scalar_one()
        )


CSV = (
    b"region,channel,revenue,units,order_date\n"
    b"Riyadh,Online,100,1,2026-01-05\n"
    b"Jeddah,Store,200,4,2026-01-05\n"
    b"Riyadh,Store,50,2,2026-01-06\n"
    b"Dammam,Online,70,3,2026-01-07\n"
    b"Jeddah,Online,30,1,2026-01-07\n"
    b"Riyadh,Online,25,5,2026-01-08\n"
)


def test_native_charts_saved_charts_and_rbac_deletion(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    app = create_app(settings)
    mig_engine = create_db_engine(settings.migrator_database_url, pool_size=1, max_overflow=0)
    mig = create_session_factory(mig_engine)
    suffix = uuid4().hex[:8]
    try:
        with TestClient(app) as owner:
            reg, csrf = _register(owner, f"viz-owner-{suffix}@example.com", f"Viz Org {suffix}")
            tenant_id = (
                UUID(reg["user"]["tenant_id"])
                if "tenant_id" in reg["user"]
                else UUID(reg["memberships"][0]["tenant_id"])
            )
            ws_id = UUID(reg["memberships"][0]["workspace_id"])
            owner_id = UUID(reg["user"]["id"])
            hdr = {"X-CSRF-Token": csrf}
            project_id = owner.post(
                f"/api/v1/workspaces/{ws_id}/projects", json={"name": "Viz Project"}, headers=hdr
            ).json()["id"]
            dataset_id = _upload(owner, csrf, project_id, CSV)

            # --- Native chart data for every chart type (deterministic Pandas aggregation)
            specs = {
                "bar": {"x_field": "region", "y_field": "revenue"},
                "horizontal_bar": {"x_field": "region", "y_field": "revenue"},
                "line": {"x_field": "order_date", "y_field": "revenue"},
                "area": {"x_field": "order_date", "y_field": "units", "aggregation": "avg"},
                "pie": {"x_field": "channel", "y_field": "revenue"},
                "donut": {"x_field": "region", "aggregation": "count"},
                "scatter": {"x_field": "units", "y_field": "revenue"},
                "histogram": {"x_field": "revenue", "bins": 4},
                "stacked_bar": {
                    "x_field": "region",
                    "y_field": "revenue",
                    "series_field": "channel",
                },
                "grouped_bar": {"x_field": "region", "y_field": "units", "series_field": "channel"},
            }
            for ctype, extra in specs.items():
                res = owner.post(
                    f"/api/v1/datasets/{dataset_id}/charts/data",
                    json={"chart_type": ctype, **extra},
                    headers=hdr,
                )
                assert res.status_code == 200, (ctype, res.text)
                body = res.json()
                assert body["mizan_chart"] == 1
                data = body["data"]
                assert data["chart_type"] == ctype
                if ctype == "scatter":
                    assert len(data["points"]) == 6
                elif ctype == "histogram":
                    assert sum(b["count"] for b in data["bins"]) == 6
                else:
                    assert data["categories"] and data["series"]
                    for s in data["series"]:
                        assert len(s["values"]) == len(data["categories"])
            bar = owner.post(
                f"/api/v1/datasets/{dataset_id}/charts/data",
                json={"chart_type": "bar", "x_field": "region", "y_field": "revenue"},
                headers=hdr,
            ).json()["data"]
            assert dict(zip(bar["categories"], bar["series"][0]["values"])) == {
                "Jeddah": 230.0,
                "Riyadh": 175.0,
                "Dammam": 70.0,
            }

            # --- Incompatible fields -> bilingual 422
            bad = owner.post(
                f"/api/v1/datasets/{dataset_id}/charts/data",
                json={"chart_type": "scatter", "x_field": "region", "y_field": "revenue"},
                headers=hdr,
            )
            assert bad.status_code == 422
            detail = bad.json()["detail"]
            assert detail["code"] == "incompatible_field" and detail["field"] == "x_field"
            assert detail["message_en"] and detail["message_ar"]
            bad2 = owner.post(
                f"/api/v1/datasets/{dataset_id}/charts/data",
                json={"chart_type": "stacked_bar", "x_field": "region", "y_field": "revenue"},
                headers=hdr,
            )
            assert bad2.status_code == 422 and bad2.json()["detail"]["field"] == "series_field"

            # --- AI spec -> native spec conversion with server-computed data
            ai = owner.post(
                f"/api/v1/datasets/{dataset_id}/charts/from-ai-spec",
                json={
                    "chart_type": "doughnut",
                    "title_en": "Revenue share",
                    "x_column": "region",
                    "y_column": "revenue",
                    "data": [999, 999],
                },
                headers=hdr,
            )
            assert ai.status_code == 200, ai.text
            assert ai.json()["spec"]["chart_type"] == "donut"
            assert ai.json()["source"] == "ai_generated"
            assert 999 not in ai.json()["data"]["series"][0]["values"]
            assert (
                owner.post(
                    f"/api/v1/datasets/{dataset_id}/charts/from-ai-spec",
                    json={"hello": "world"},
                    headers=hdr,
                ).status_code
                == 422
            )

            # --- Saved charts: create / edit (type switch) / duplicate / list
            created = owner.post(
                f"/api/v1/datasets/{dataset_id}/saved-charts",
                json={
                    "spec": {
                        "chart_type": "bar",
                        "x_field": "region",
                        "y_field": "revenue",
                        "title": "Rev",
                    }
                },
                headers=hdr,
            )
            assert created.status_code == 201, created.text
            chart_id = created.json()["id"]
            edited = owner.put(
                f"/api/v1/datasets/{dataset_id}/saved-charts/{chart_id}",
                json={
                    "spec": {
                        "chart_type": "pie",
                        "x_field": "region",
                        "y_field": "revenue",
                        "title": "Rev",
                    }
                },
                headers=hdr,
            )
            assert edited.status_code == 200 and edited.json()["spec"]["chart_type"] == "pie"
            assert (
                owner.post(
                    f"/api/v1/datasets/{dataset_id}/saved-charts",
                    json={"spec": {"chart_type": "histogram", "x_field": "region"}},
                    headers=hdr,
                ).status_code
                == 422
            )
            dup = owner.post(
                f"/api/v1/datasets/{dataset_id}/saved-charts",
                json={"spec": {**edited.json()["spec"], "title": "Rev (copy)"}},
                headers=hdr,
            )
            assert dup.status_code == 201
            listed = owner.get(f"/api/v1/datasets/{dataset_id}/saved-charts").json()
            assert {c["id"] for c in listed} == {chart_id, dup.json()["id"]}
            # Hidden chart library never appears as a dashboard
            assert owner.get(f"/api/v1/projects/{project_id}/dashboards").json() == []

            # --- Dashboard + report to delete
            dash = owner.post(
                f"/api/v1/datasets/{dataset_id}/dashboards",
                json={
                    "title": "Delete Me",
                    "widgets": [
                        {"id": "w1", "kind": "chart", "title": "A", "native": bar},
                        {"id": "w2", "kind": "chart", "title": "B"},
                        {"title": "legacy widget without id"},
                    ],
                },
                headers=hdr,
            ).json()
            dash_id = dash["id"]
            report = owner.post(
                f"/api/v1/datasets/{dataset_id}/reports/assemble", json={}, headers=hdr
            )
            assert report.status_code == 201, report.text
            report_id = report.json()["id"]

            # --- Viewer: 403 on every delete
            _provision(
                mig,
                tenant_id=tenant_id,
                workspace_id=ws_id,
                owner_id=owner_id,
                email=f"viz-viewer-{suffix}@example.com",
                role="viewer",
            )
            _provision(
                mig,
                tenant_id=tenant_id,
                workspace_id=ws_id,
                owner_id=owner_id,
                email=f"viz-analyst-{suffix}@example.com",
                role="analyst",
            )
            with TestClient(app) as viewer:
                vcsrf = _login(viewer, f"viz-viewer-{suffix}@example.com")
                vh = {"X-CSRF-Token": vcsrf}
                assert viewer.get(f"/api/v1/datasets/{dataset_id}/saved-charts").status_code == 200
                assert viewer.delete(f"/api/v1/dashboards/{dash_id}", headers=vh).status_code == 403
                assert (
                    viewer.delete(
                        f"/api/v1/dashboards/{dash_id}/widgets/w1", headers=vh
                    ).status_code
                    == 403
                )
                assert viewer.delete(f"/api/v1/reports/{report_id}", headers=vh).status_code == 403
                assert (
                    viewer.delete(
                        f"/api/v1/datasets/{dataset_id}/saved-charts/{chart_id}", headers=vh
                    ).status_code
                    == 403
                )
                assert (
                    viewer.post(
                        f"/api/v1/datasets/{dataset_id}/saved-charts",
                        json={
                            "spec": {"chart_type": "bar", "x_field": "region", "y_field": "revenue"}
                        },
                        headers=vh,
                    ).status_code
                    == 403
                )

            # --- Analyst cannot delete what the owner created (ownership)
            with TestClient(app) as analyst:
                acsrf = _login(analyst, f"viz-analyst-{suffix}@example.com")
                ah = {"X-CSRF-Token": acsrf}
                assert (
                    analyst.delete(
                        f"/api/v1/datasets/{dataset_id}/saved-charts/{chart_id}", headers=ah
                    ).status_code
                    == 403
                )
                own = analyst.post(
                    f"/api/v1/datasets/{dataset_id}/saved-charts",
                    json={
                        "spec": {"chart_type": "line", "x_field": "order_date", "y_field": "units"}
                    },
                    headers=ah,
                )
                assert own.status_code == 201
                assert (
                    analyst.delete(
                        f"/api/v1/datasets/{dataset_id}/saved-charts/{own.json()['id']}", headers=ah
                    ).status_code
                    == 204
                )

            # --- Other tenant: 404 (no IDOR / no existence leak)
            with TestClient(app) as other:
                _, ocsrf = _register(
                    other, f"viz-other-{suffix}@example.com", f"Other Viz {suffix}"
                )
                oh = {"X-CSRF-Token": ocsrf}
                assert other.delete(f"/api/v1/dashboards/{dash_id}", headers=oh).status_code == 404
                assert (
                    other.delete(f"/api/v1/dashboards/{dash_id}/widgets/w1", headers=oh).status_code
                    == 404
                )
                assert other.delete(f"/api/v1/reports/{report_id}", headers=oh).status_code == 404
                assert (
                    other.delete(
                        f"/api/v1/datasets/{dataset_id}/saved-charts/{chart_id}", headers=oh
                    ).status_code
                    == 404
                )

            # --- Owner deletes: widget, legacy widget by index, saved chart, report, dashboard
            w_del = owner.delete(f"/api/v1/dashboards/{dash_id}/widgets/w1", headers=hdr)
            assert w_del.status_code == 200, w_del.text
            assert [w.get("id") for w in w_del.json()["widgets"]] == ["w2", None]
            legacy_del = owner.delete(f"/api/v1/dashboards/{dash_id}/widgets/index-1", headers=hdr)
            assert legacy_del.status_code == 200 and len(legacy_del.json()["widgets"]) == 1
            assert (
                owner.delete(
                    f"/api/v1/dashboards/{dash_id}/widgets/missing", headers=hdr
                ).status_code
                == 404
            )
            assert "dashboard.widget_deleted" in _audit_actions(mig, dash_id)

            assert (
                owner.delete(
                    f"/api/v1/datasets/{dataset_id}/saved-charts/{chart_id}", headers=hdr
                ).status_code
                == 204
            )
            assert chart_id not in {
                c["id"] for c in owner.get(f"/api/v1/datasets/{dataset_id}/saved-charts").json()
            }
            assert "chart.deleted" in _audit_actions(mig, chart_id)

            assert owner.delete(f"/api/v1/reports/{report_id}", headers=hdr).status_code == 204
            assert owner.get(f"/api/v1/projects/{project_id}/reports").json() == []
            assert "report.deleted" in _audit_actions(mig, report_id)
            assert owner.delete(f"/api/v1/reports/{report_id}", headers=hdr).status_code == 404

            if not _app_role_can_delete_dashboards(mig, settings.app_db_user):
                pytest.skip(
                    "App DB role lacks DELETE on dashboards (migration 20261208_0015 not applied)"
                )
            assert owner.delete(f"/api/v1/dashboards/{dash_id}", headers=hdr).status_code == 204
            assert owner.get(f"/api/v1/projects/{project_id}/dashboards").json() == []
            assert "dashboard.deleted" in _audit_actions(mig, dash_id)
            with mig() as db:
                # Widgets are embedded in the dashboard row: nothing referencing it may remain.
                remaining = db.execute(
                    text("SELECT count(*) FROM dashboards WHERE id = :id"), {"id": dash_id}
                ).scalar_one()
                assert remaining == 0
                orphan_widgets = db.execute(
                    text(
                        "SELECT count(*) FROM dashboards d, jsonb_array_elements(d.widgets) w "
                        "WHERE w->>'dashboard_id' = :id"
                    ),
                    {"id": dash_id},
                ).scalar_one()
                assert orphan_widgets == 0
            assert owner.delete(f"/api/v1/dashboards/{dash_id}", headers=hdr).status_code == 404
    finally:
        mig_engine.dispose()
