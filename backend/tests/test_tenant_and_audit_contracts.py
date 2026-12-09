"""Contract unit tests for sealed TenantContext and AuditRecordCreate guardrails."""

from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.modules.audit.schemas import AuditRecordCreate
from app.modules.tenants.schemas import (
    TenantContext,
    issue_system_tenant_context,
    issue_verified_tenant_context,
)


def test_tenant_context_blocks_direct_unverified_construction() -> None:
    with pytest.raises(ValidationError, match="TenantContext cannot be constructed directly"):
        TenantContext(tenant_id=uuid4(), user_id=uuid4(), role="member")


def test_tenant_context_issuers_enforce_actor_binding() -> None:
    with pytest.raises(ValidationError):
        issue_verified_tenant_context(tenant_id=uuid4(), user_id=None, role="member")  # type: ignore[arg-type]

    verified = issue_verified_tenant_context(
        tenant_id=uuid4(),
        user_id=uuid4(),
        role="workspace_admin",
    )
    assert verified.role == "workspace_admin"

    sys_ctx = issue_system_tenant_context(tenant_id=uuid4())
    assert sys_ctx.role == "system"
    assert sys_ctx.user_id is None


def test_audit_record_requires_actor_id_for_human_or_admin_actions() -> None:
    with pytest.raises(ValidationError):
        AuditRecordCreate(
            actor_id=None,
            actor_type="user",
            action="project.created",
            resource_type="project",
            correlation_id="corr-1",
        )

    system_event = AuditRecordCreate(
        actor_id=None,
        actor_type="system",
        action="tenant.initialized",
        resource_type="tenant",
        correlation_id="corr-2",
    )
    assert system_event.actor_id is None


def test_audit_record_rejects_secrets_and_raw_dataset_payloads() -> None:
    with pytest.raises(ValidationError, match="sensitive or raw dataset"):
        AuditRecordCreate(
            actor_id=uuid4(),
            actor_type="user",
            action="dataset.registered",
            resource_type="dataset",
            metadata={"nested": {"api_key": "should-never-be-logged"}},
            correlation_id="corr-3",
        )

    with pytest.raises(ValidationError, match="sensitive or raw dataset"):
        AuditRecordCreate(
            actor_id=uuid4(),
            actor_type="user",
            action="dataset.registered",
            resource_type="dataset",
            metadata={"raw_rows": [{"col": 1}]},
            correlation_id="corr-4",
        )
