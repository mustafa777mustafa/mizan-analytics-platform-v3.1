"""Phase 04 tests: YAML CrewAI adapter, RuleNarrator, 5% grounding guardrail, & approval gate."""

import json
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import ROOT_ENV_FILE, Settings
from app.db.engine import create_session_factory
from app.main import create_app
from app.modules.agents.crewai_adapter import CrewAIAdapter, load_agents_yaml, load_tasks_yaml
from app.modules.agents.guardrail import NumericGroundingGuardrail
from app.modules.eda.schemas import ColumnProfileRead, ExploratoryContextRead, KpiCandidateRead


def _sample_context(dataset_id=None) -> ExploratoryContextRead:
    from datetime import UTC, datetime

    return ExploratoryContextRead(
        dataset_id=dataset_id or uuid4(),
        dataset_name="Sales",
        version_number=1,
        source_type="csv",
        row_count=3,
        column_count=2,
        duplicate_row_count=1,
        memory_estimate_bytes=256,
        columns=[
            ColumnProfileRead(
                name="region",
                dtype="object",
                semantic_kind="categorical",
                non_null_count=3,
                null_count=0,
                null_ratio=0.0,
                unique_count=2,
            ),
            ColumnProfileRead(
                name="revenue",
                dtype="int64",
                semantic_kind="numeric",
                non_null_count=3,
                null_count=0,
                null_ratio=0.0,
                unique_count=2,
                min_value=1000.0,
                max_value=2300.0,
                mean=1433.33,
                median=1000.0,
                std=750.56,
                q25=1000.0,
                q75=1650.0,
            ),
        ],
        kpi_candidates=[
            KpiCandidateRead(
                key="sum_revenue",
                label_ar="مجموع revenue",
                label_en="Sum of revenue",
                column="revenue",
                metric_type="sum",
                value=4300.0,
                formatted_value="4,300.00",
            )
        ],
        sandbox_duration_ms=12.0,
        profiled_at=datetime.now(UTC),
    )


def _pg_settings(tmp_path: Path) -> Settings:
    base = Settings(_env_file=ROOT_ENV_FILE if ROOT_ENV_FILE.exists() else None)
    if not base.database_url:
        pytest.skip("DATABASE_URL not configured; skipping live PG16 Phase 04 test")
    return Settings(
        _env_file=None,
        app_env="test",
        database_url=base.database_url,
        migrator_database_url=base.migrator_database_url,
        app_db_user=base.app_db_user,
        db_pool_size=1,
        db_max_overflow=0,
        storage_backend="local",
        local_storage_dir=str(tmp_path / "storage"),
        local_storage_signing_key="phase-04-agents-test-signing-key!!",
        sandbox_work_dir=str(tmp_path / "sandbox"),
        llm_provider="none",
        ai_provider="none",
        groq_enabled=False,
        groq_api_keys="",
        mizan_ai_provider="none",
        numeric_grounding_tolerance=0.05,
        auth_rate_limit_max_attempts=50,
    )


def test_yaml_configs_and_real_crewai_agent_instantiation() -> None:
    """YAML agent/task definitions load cleanly and instantiate real CrewAI Agents."""
    agents_cfg = load_agents_yaml()
    tasks_cfg = load_tasks_yaml()
    assert {
        "orchestrator",
        "data_understanding",
        "data_quality",
        "data_cleaning",
        "feature_engineering",
        "eda",
        "kpi_metrics",
        "visualization",
        "insights",
        "reporting",
    }.issubset(agents_cfg.keys())
    assert {"analyze_dataset", "propose_mutation"}.issubset(tasks_cfg.keys())

    adapter = CrewAIAdapter(
        settings=Settings(
            _env_file=None,
            app_env="test",
            llm_provider="openai",
            llm_model="gpt-4o-mini",
            llm_api_key="sk-test-placeholder-never-called",
        )
    )
    crewai_agents = adapter.build_crewai_agents()
    assert set(crewai_agents.keys()) == {"eda", "kpi_metrics", "insights"}


def test_numeric_grounding_guardrail_five_percent_tolerance() -> None:
    """Guardrail accepts claims within 5% tolerance and rejects >5% hallucinations."""
    guardrail = NumericGroundingGuardrail(tolerance=0.05)
    ctx = _sample_context()

    # 4,400 is +2.3% from 4,300 -> within 5% -> PASS
    ok_res = guardrail.validate_narrative(
        text="Total revenue is approximately 4,400 across 3 rows.",
        context=ctx,
    )
    assert ok_res.passed is True
    assert ok_res.total_numbers_checked == 2

    # 9,500 deviates far beyond 5% -> FAIL
    bad_res = guardrail.validate_narrative(
        text="Total revenue reached 9,500 across 3 rows.",
        context=ctx,
    )
    assert bad_res.passed is False
    assert len(bad_res.violations) == 1
    assert "9,500" in bad_res.violations[0]


def test_phase_04_offline_crewai_guardrail_and_approval_gated_mutation_pg16(
    tmp_path: Path,
) -> None:
    """Verify offline RuleNarrator, CrewAI 5% fallback, AST check, and immutable v2 on approve."""
    settings = _pg_settings(tmp_path)
    app = create_app(settings)

    with TestClient(app) as client:
        suffix = uuid4().hex[:8]
        reg = client.post(
            "/api/v1/auth/register",
            json={
                "email": f"agents-{suffix}@example.com",
                "password": "StrongMizanPass!2026",
                "full_name": "Agent Owner",
                "organization_name": f"Agent Org {suffix}",
            },
        ).json()
        csrf = reg["csrf_token"]
        ws_id = reg["memberships"][0]["workspace_id"]
        proj = client.post(
            f"/api/v1/workspaces/{ws_id}/projects",
            json={"name": "CrewAI Analytics Project"},
            headers={"X-CSRF-Token": csrf},
        ).json()

        csv_payload = (
            b"customer_email,region,revenue\n"
            b"sara@corp.sa,Riyadh,1000\n"
            b"sara@corp.sa,Riyadh,1000\n"
            b"omar@corp.sa,Jeddah,2300\n"
        )
        init_res = client.post(
            f"/api/v1/projects/{proj['id']}/datasets/uploads/init",
            json={
                "name": "Regional Sales",
                "source_type": "csv",
                "original_filename": "regional_sales.csv",
                "content_type": "text/csv",
                "byte_size": len(csv_payload),
            },
            headers={"X-CSRF-Token": csrf},
        ).json()
        assert (
            client.put(
                init_res["upload_url"],
                content=csv_payload,
                headers=init_res["required_headers"],
            ).status_code
            == 200
        )
        client.post(
            f"/api/v1/datasets/{init_res['dataset_id']}/uploads/{init_res['upload_id']}/complete",
            json={},
            headers={"X-CSRF-Token": csrf},
        )
        dataset_id = init_res["dataset_id"]

        # 1. Offline analyze (LLM_PROVIDER=none -> RuleNarrator + 5% guardrail PASS)
        analyze_res = client.post(
            f"/api/v1/datasets/{dataset_id}/analyze",
            json={"question": "What is the total revenue?"},
            headers={"X-CSRF-Token": csrf},
        )
        assert analyze_res.status_code == 200, analyze_res.text
        analyze_body = analyze_res.json()
        assert analyze_body["mode"] == "offline_rule_narrator"
        assert analyze_body["grounding"]["passed"] is True
        assert "4,300.00" in analyze_body["summary_en"]

        # 2. Mocked CrewAI hallucination test (>5% error triggers guardrail fallback + PII masked)
        captured_prompts: list[dict] = []

        def _hallucinating_llm(safe_ctx: dict, _question: str) -> dict[str, str]:
            captured_prompts.append(safe_ctx)
            return {
                "summary_ar": "إجمالي الإيرادات 999999 ريال",
                "summary_en": "Total revenue is 999999 SAR across 3 rows.",
            }

        orig_crew = app.state.agent_service._crewai
        app.state.agent_service._crewai = CrewAIAdapter(
            settings=settings,
            llm_runner=_hallucinating_llm,
        )
        try:
            fallback_res = client.post(
                f"/api/v1/datasets/{dataset_id}/analyze",
                json={"question": "Summarize revenue"},
                headers={"X-CSRF-Token": csrf},
            )
            assert fallback_res.status_code == 200
            fallback_body = fallback_res.json()
        finally:
            app.state.agent_service._crewai = orig_crew

        assert fallback_body["mode"] == "crewai_fallback_guardrail_triggered"
        assert fallback_body["grounding"]["passed"] is False
        assert "999999" not in fallback_body["summary_en"]
        assert "4,300.00" in fallback_body["summary_en"]
        # Zero raw PII passed to LLM prompt context
        assert "sara@corp.sa" not in json.dumps(captured_prompts)

        # 3. Forbidden AST Python code rejected cleanly on proposal create (422)
        bad_prop = client.post(
            f"/api/v1/datasets/{dataset_id}/proposals",
            json={
                "intent": "Unsafe transform",
                "custom_python_code": "import os\nos.system('id')\n",
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert bad_prop.status_code == 422

        # 4. Create pending deduplication ExecutionProposal -> v1 unchanged until approved!
        prop_res = client.post(
            f"/api/v1/datasets/{dataset_id}/proposals",
            json={"intent": "Remove duplicate rows from dataset"},
            headers={"X-CSRF-Token": csrf},
        )
        assert prop_res.status_code == 201, prop_res.text
        prop = prop_res.json()
        assert prop["approval_status"] == "pending_approval"
        assert prop["mutates_data"] is True

        ds_before = client.get(f"/api/v1/datasets/{dataset_id}").json()
        assert ds_before["current_version_number"] == 1

        # 5. Approve proposal -> runs in SandboxRunner -> creates immutable v2 with 2 rows!
        approve_res = client.post(
            f"/api/v1/proposals/{prop['id']}/approve",
            headers={"X-CSRF-Token": csrf},
        )
        assert approve_res.status_code == 200, approve_res.text
        approved = approve_res.json()
        assert approved["approval_status"] == "approved"
        assert approved["resulting_version_number"] == 2

        ds_after = client.get(f"/api/v1/datasets/{dataset_id}").json()
        assert ds_after["current_version_number"] == 2
        assert len(ds_after["versions"]) == 2

        prof_v2 = client.get(f"/api/v1/datasets/{dataset_id}/profile?version_number=2").json()
        assert prof_v2["context"]["row_count"] == 2
        assert prof_v2["context"]["duplicate_row_count"] == 0

        # 6. Create & reject a second proposal -> creates zero new versions
        prop2 = client.post(
            f"/api/v1/datasets/{dataset_id}/proposals",
            json={"intent": "Normalize whitespace"},
            headers={"X-CSRF-Token": csrf},
        ).json()
        rej = client.post(
            f"/api/v1/proposals/{prop2['id']}/reject",
            json={"note": "Not needed"},
            headers={"X-CSRF-Token": csrf},
        )
        assert rej.status_code == 200
        assert rej.json()["approval_status"] == "rejected"
        assert client.get(f"/api/v1/datasets/{dataset_id}").json()["current_version_number"] == 2

        # 7. Verify FORCE RLS on execution_proposals + cross-tenant 403
        app_factory = create_session_factory(app.state.db_engine)
        with app_factory() as db:
            assert db.execute(text("SELECT count(*) FROM execution_proposals")).scalar_one() == 0

        other_client = TestClient(app)
        other_reg = other_client.post(
            "/api/v1/auth/register",
            json={
                "email": f"other-ag-{suffix}@example.com",
                "password": "StrongMizanPass!2026",
                "full_name": "Other Agent User",
                "organization_name": f"Other Ag Org {suffix}",
            },
        ).json()
        assert (
            other_client.post(
                f"/api/v1/datasets/{dataset_id}/analyze",
                json={"question": "Leak test"},
                headers={"X-CSRF-Token": other_reg["csrf_token"]},
            ).status_code
            == 403
        )
        assert (
            other_client.post(
                f"/api/v1/proposals/{prop2['id']}/approve",
                headers={"X-CSRF-Token": other_reg["csrf_token"]},
            ).status_code
            == 403
        )
