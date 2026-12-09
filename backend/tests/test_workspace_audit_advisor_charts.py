"""Integration tests for Workspace CRUD, Audit Log Query/Immutability, AI Feature Advisor, and Chart Editor."""

from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import create_app
from app.modules.audit.repository import AuditRepository


def _register_and_login(client: TestClient, suffix: str) -> tuple[str, str]:
    email = f"owner-{suffix}@mizan.example"
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword!123",
            "full_name": "Workspace Owner",
            "tenant_name": f"Tenant {suffix}",
            "workspace_name": f"Primary WS {suffix}",
        },
    )
    assert reg.status_code == 201, reg.text
    csrf = reg.json()["csrf_token"]
    return csrf, reg.json()["memberships"][0]["workspace_id"]


def test_workspace_lifecycle_and_audit_query_immutability() -> None:
    app = create_app()
    suffix = uuid4().hex[:8]
    with TestClient(app) as client:
        csrf, primary_ws_id = _register_and_login(client, suffix)

        # Create a second workspace
        ws2 = client.post(
            "/api/v1/workspaces",
            json={"name": f"Secondary WS {suffix}"},
            headers={"X-CSRF-Token": csrf},
        )
        assert ws2.status_code == 201, ws2.text
        ws2_id = ws2.json()["id"]

        # Rename second workspace
        renamed = client.patch(
            f"/api/v1/workspaces/{ws2_id}",
            json={"name": f"Renamed WS {suffix}"},
            headers={"X-CSRF-Token": csrf},
        )
        assert renamed.status_code == 200, renamed.text
        assert renamed.json()["name"] == f"Renamed WS {suffix}"

        # Archive & restore second workspace
        archived = client.patch(
            f"/api/v1/workspaces/{ws2_id}",
            json={"status": "archived"},
            headers={"X-CSRF-Token": csrf},
        )
        assert archived.status_code == 200
        assert archived.json()["status"] == "archived"

        restored = client.patch(
            f"/api/v1/workspaces/{ws2_id}",
            json={"status": "active"},
            headers={"X-CSRF-Token": csrf},
        )
        assert restored.status_code == 200
        assert restored.json()["status"] == "active"

        # Create a project inside ws2 and verify non-empty workspace delete is blocked (409)
        proj = client.post(
            f"/api/v1/workspaces/{ws2_id}/projects",
            json={"name": "Blocked Project", "description": "Blocks delete"},
            headers={"X-CSRF-Token": csrf},
        )
        assert proj.status_code == 201
        blocked_del = client.delete(
            f"/api/v1/workspaces/{ws2_id}",
            headers={"X-CSRF-Token": csrf},
        )
        assert blocked_del.status_code == 409

        # Cannot archive the only remaining active workspace if ws2 is archived first
        assert (
            client.patch(
                f"/api/v1/workspaces/{ws2_id}",
                json={"status": "archived"},
                headers={"X-CSRF-Token": csrf},
            ).status_code
            == 200
        )
        last_arch = client.patch(
            f"/api/v1/workspaces/{primary_ws_id}",
            json={"status": "archived"},
            headers={"X-CSRF-Token": csrf},
        )
        assert last_arch.status_code == 409

        # Create a third empty workspace and delete it cleanly
        ws3 = client.post(
            "/api/v1/workspaces",
            json={"name": f"Empty WS {suffix}"},
            headers={"X-CSRF-Token": csrf},
        )
        assert ws3.status_code == 201
        ws3_id = ws3.json()["id"]
        deleted = client.delete(
            f"/api/v1/workspaces/{ws3_id}",
            headers={"X-CSRF-Token": csrf},
        )
        assert deleted.status_code == 200, deleted.text

        # Query audit log with action filter and pagination
        audit_q = client.get("/api/v1/audit/query?action=workspace&limit=5&offset=0")
        assert audit_q.status_code == 200, audit_q.text
        body = audit_q.json()
        assert body["total"] >= 5
        assert len(body["items"]) <= 5
        actions = [item["action"] for item in body["items"]]
        assert any(a.startswith("workspace.") for a in actions)

        # Verify AuditRepository & API expose no update/delete mutation surface
        assert not hasattr(AuditRepository, "update")
        assert not hasattr(AuditRepository, "delete")
        assert client.delete("/api/v1/audit").status_code in (404, 405)


def test_feature_advisor_chart_editor_and_stage4_eda() -> None:
    app = create_app()
    suffix = uuid4().hex[:8]
    with TestClient(app) as client:
        csrf, ws_id = _register_and_login(client, suffix)
        proj = client.post(
            f"/api/v1/workspaces/{ws_id}/projects",
            json={"name": "Advisor Project", "description": "EDA & Chart tests"},
            headers={"X-CSRF-Token": csrf},
        )
        assert proj.status_code == 201
        project_id = proj.json()["id"]

        csv_bytes = (
            "order_date,region,product,sales_revenue,profit\n"
            "2025-01-01,Riyadh,WidgetA,1200,400\n"
            "2025-01-02,Jeddah,WidgetB,1500,500\n"
            "2025-01-03,Riyadh,WidgetA,1800,600\n"
            "2025-01-04,Dammam,WidgetC,900,200\n"
            "2025-01-05,Jeddah,WidgetB,2100,750\n"
            "2025-01-06,Riyadh,WidgetA,1600,550\n"
            "2025-01-07,Dammam,WidgetC,1100,320\n"
            "2025-01-08,Jeddah,WidgetB,2400,880\n"
            "2025-01-09,Riyadh,WidgetA,1950,640\n"
            "2025-01-10,Dammam,WidgetC,1300,410\n"
        ).encode("utf-8")

        init_res = client.post(
            f"/api/v1/projects/{project_id}/datasets/uploads/init",
            json={
                "name": "Sales Sample CSV",
                "source_type": "csv",
                "original_filename": "sales_sample.csv",
                "content_type": "text/csv",
                "byte_size": len(csv_bytes),
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert init_res.status_code == 201, init_res.text
        init_data = init_res.json()
        put_res = client.put(
            init_data["upload_url"],
            content=csv_bytes,
            headers=init_data["required_headers"],
        )
        assert put_res.status_code == 200, put_res.text
        comp_res = client.post(
            f"/api/v1/datasets/{init_data['dataset_id']}/uploads/{init_data['upload_id']}/complete",
            json={},
            headers={"X-CSRF-Token": csrf},
        )
        assert comp_res.status_code == 200, comp_res.text
        ds_id = init_data["dataset_id"]

        # Feature Advisor should mark sales_analysis, time_series_analysis, geographic_analysis as recommended_now
        # and forecasting as potentially_useful (10 rows < 24)
        adv = client.post(
            f"/api/v1/datasets/{ds_id}/feature-advisor",
            json={},
            headers={"X-CSRF-Token": csrf},
        )
        assert adv.status_code == 200, adv.text
        recs = {r["feature_key"]: r for r in adv.json()["recommendations"]}
        assert recs["sales_analysis"]["status"] == "recommended_now"
        assert recs["time_series_analysis"]["status"] == "recommended_now"
        assert recs["geographic_analysis"]["status"] == "recommended_now"
        assert recs["forecasting"]["status"] == "potentially_useful"

        # Professional Chart Editor: aggregated bar chart with series, labels, unit, sorting
        chart = client.post(
            f"/api/v1/datasets/{ds_id}/charts",
            json={
                "chart_type": "bar",
                "x_column": "region",
                "y_column": "sales_revenue",
                "series_column": "product",
                "aggregation": "sum",
                "sorting": "y_desc",
                "title": "Revenue by Region & Product",
                "colors": ["#2563eb"],
                "labels": {"x_label": "Region", "y_label": "Revenue"},
                "legend_visible": True,
                "unit": "SAR",
                "size": "lg",
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert chart.status_code == 200, chart.text
        fig = chart.json()["plotly_figure"]
        assert len(fig["data"]) >= 1
        assert fig["layout"]["yaxis"]["title"]["text"] == "Revenue (SAR)"

        # Invalid column must fail with 422
        bad_chart = client.post(
            f"/api/v1/datasets/{ds_id}/charts",
            json={"chart_type": "bar", "x_column": "nonexistent_col"},
            headers={"X-CSRF-Token": csrf},
        )
        assert bad_chart.status_code == 422

        # Workflow Stage 4 must return eda_summary and feature_advisor
        wf = client.post(
            f"/api/v1/projects/{project_id}/workflows",
            json={"dataset_id": ds_id, "execution_mode": "guided", "business_context": "sales"},
            headers={"X-CSRF-Token": csrf},
        )
        assert wf.status_code == 201, wf.text
        wf_id = wf.json()["id"]
        for st_num in (1, 2, 3, 4):
            res = client.post(
                f"/api/v1/workflows/{wf_id}/stages/{st_num}/action",
                json={"action": "execute_manual"},
                headers={"X-CSRF-Token": csrf},
            )
            assert res.status_code == 200, res.text
        st4_out = res.json()["stages"][3]["output_summary"]
        assert "eda_summary" in st4_out
        assert "feature_advisor" in st4_out
