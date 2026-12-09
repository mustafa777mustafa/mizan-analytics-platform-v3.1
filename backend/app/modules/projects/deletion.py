"""Ordered, tenant-scoped permanent deletion cascades (projects, datasets, versions, results).

Every helper runs inside an already-open ``TenantBoundSession`` so the whole cascade commits or
rolls back as one transaction under FORCE RLS. Each statement also filters on the bound tenant
explicitly (defence in depth on top of the RLS policies).

Storage objects are never deleted inline: callers collect object keys and enqueue them on the
``storage_cleanup_outbox`` within the same transaction; the cleanup service removes the objects
after commit and retries with backoff on failure (no orphaned objects, no dangling rows).
"""

from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import text

from app.db.session import TenantBoundSession


@dataclass(slots=True)
class CascadeCounts:
    """Row counts removed by a cascade (returned to callers and written to audit metadata)."""

    datasets: int = 0
    versions: int = 0
    profiles: int = 0
    proposals: int = 0
    kpis: int = 0
    dashboards: int = 0
    reports: int = 0
    preprocessing_records: int = 0
    workflow_runs: int = 0
    lineage_edges: int = 0
    upload_sessions: int = 0
    memory_entries: int = 0
    object_keys: set[str] = field(default_factory=set)

    def merge(self, other: "CascadeCounts") -> None:
        for name in (
            "datasets",
            "versions",
            "profiles",
            "proposals",
            "kpis",
            "dashboards",
            "reports",
            "preprocessing_records",
            "workflow_runs",
            "lineage_edges",
            "upload_sessions",
            "memory_entries",
        ):
            setattr(self, name, getattr(self, name) + getattr(other, name))
        self.object_keys |= other.object_keys

    def as_metadata(self) -> dict[str, int]:
        return {
            "datasets": self.datasets,
            "versions": self.versions,
            "profiles": self.profiles,
            "proposals": self.proposals,
            "kpis": self.kpis,
            "dashboards": self.dashboards,
            "reports": self.reports,
            "preprocessing_records": self.preprocessing_records,
            "workflow_runs": self.workflow_runs,
            "lineage_edges": self.lineage_edges,
            "upload_sessions": self.upload_sessions,
            "memory_entries": self.memory_entries,
            "storage_objects": len(self.object_keys),
        }


def _exec(bound: TenantBoundSession, sql: str, params: dict) -> int:
    res = bound.session.execute(text(sql), {"tid": bound.tenant_context.tenant_id, **params})
    return int(res.rowcount or 0)


def collect_dataset_object_keys(bound: TenantBoundSession, dataset_id: UUID) -> set[str]:
    """All storage keys a dataset may own: current pointer, every version, every upload."""
    params = {"tid": bound.tenant_context.tenant_id, "did": dataset_id}
    keys: set[str] = set()
    for sql in (
        "SELECT storage_key FROM dataset_metadata WHERE tenant_id = :tid AND id = :did",
        "SELECT storage_key FROM dataset_versions WHERE tenant_id = :tid AND dataset_id = :did",
        "SELECT object_key FROM dataset_upload_sessions "
        "WHERE tenant_id = :tid AND dataset_id = :did",
    ):
        for (key,) in bound.session.execute(text(sql), params).all():
            if key:
                keys.add(key)
    return keys


def delete_workflow_run_rows(bound: TenantBoundSession, run_ids: list[UUID]) -> CascadeCounts:
    """Delete workflow runs (stages cascade) and results/lineage that only describe those runs."""
    counts = CascadeCounts()
    if not run_ids:
        return counts
    p = {"runs": run_ids}
    counts.lineage_edges += _exec(
        bound,
        "DELETE FROM data_lineage_edges WHERE tenant_id = :tid AND workflow_run_id = ANY(:runs)",
        p,
    )
    # Preprocessing history and reports belong to the dataset; detach them from the run.
    _exec(
        bound,
        "UPDATE preprocessing_operations_log SET workflow_run_id = NULL "
        "WHERE tenant_id = :tid AND workflow_run_id = ANY(:runs)",
        p,
    )
    _exec(
        bound,
        "UPDATE preprocessing_recommendations SET workflow_run_id = NULL "
        "WHERE tenant_id = :tid AND workflow_run_id = ANY(:runs)",
        p,
    )
    _exec(
        bound,
        "UPDATE final_reports SET workflow_run_id = NULL "
        "WHERE tenant_id = :tid AND workflow_run_id = ANY(:runs)",
        p,
    )
    counts.workflow_runs += _exec(
        bound, "DELETE FROM workflow_runs WHERE tenant_id = :tid AND id = ANY(:runs)", p
    )
    return counts


def purge_dataset_rows(bound: TenantBoundSession, dataset_id: UUID) -> CascadeCounts:
    """Delete a dataset and every dependent row in FK-safe order (versions via DEFINER gate)."""
    counts = CascadeCounts()
    counts.object_keys = collect_dataset_object_keys(bound, dataset_id)
    p = {"did": dataset_id, "dtext": str(dataset_id), "dprefix": f"{dataset_id}:%"}

    run_ids = [
        r[0]
        for r in bound.session.execute(
            text("SELECT id FROM workflow_runs WHERE tenant_id = :tid AND dataset_id = :did"),
            {"tid": bound.tenant_context.tenant_id, "did": dataset_id},
        ).all()
    ]
    counts.merge(delete_workflow_run_rows(bound, run_ids))

    counts.lineage_edges += _exec(
        bound,
        "DELETE FROM data_lineage_edges WHERE tenant_id = :tid "
        "AND (source_node_id = :dtext OR source_node_id LIKE :dprefix "
        "OR target_node_id = :dtext OR target_node_id LIKE :dprefix)",
        p,
    )
    counts.proposals += _exec(
        bound, "DELETE FROM execution_proposals WHERE tenant_id = :tid AND dataset_id = :did", p
    )
    counts.profiles += _exec(
        bound, "DELETE FROM dataset_profiles WHERE tenant_id = :tid AND dataset_id = :did", p
    )
    counts.kpis += _exec(
        bound, "DELETE FROM kpi_definitions WHERE tenant_id = :tid AND dataset_id = :did", p
    )
    counts.dashboards += _exec(
        bound, "DELETE FROM dashboards WHERE tenant_id = :tid AND dataset_id = :did", p
    )
    counts.reports += _exec(
        bound, "DELETE FROM final_reports WHERE tenant_id = :tid AND dataset_id = :did", p
    )
    counts.preprocessing_records += _exec(
        bound,
        "DELETE FROM preprocessing_operations_log WHERE tenant_id = :tid AND dataset_id = :did",
        p,
    )
    counts.preprocessing_records += _exec(
        bound,
        "DELETE FROM preprocessing_recommendations WHERE tenant_id = :tid AND dataset_id = :did",
        p,
    )
    counts.upload_sessions += _exec(
        bound,
        "DELETE FROM dataset_upload_sessions WHERE tenant_id = :tid AND dataset_id = :did",
        p,
    )
    counts.versions += int(
        bound.session.execute(
            text("SELECT mizan_purge_dataset_versions(:did, NULL)"), {"did": dataset_id}
        ).scalar_one()
        or 0
    )
    counts.datasets += _exec(
        bound, "DELETE FROM dataset_metadata WHERE tenant_id = :tid AND id = :did", p
    )
    return counts


def purge_dataset_version_rows(
    bound: TenantBoundSession,
    *,
    dataset_id: UUID,
    version_id: UUID,
) -> CascadeCounts:
    """Delete one non-current version plus the profiles/proposals bound to it."""
    counts = CascadeCounts()
    p = {"did": dataset_id, "vid": version_id}
    counts.proposals += _exec(
        bound,
        "DELETE FROM execution_proposals WHERE tenant_id = :tid AND dataset_id = :did "
        "AND (dataset_version_id = :vid OR resulting_version_id = :vid)",
        p,
    )
    counts.profiles += _exec(
        bound,
        "DELETE FROM dataset_profiles WHERE tenant_id = :tid AND dataset_version_id = :vid",
        p,
    )
    _exec(
        bound,
        "UPDATE preprocessing_recommendations SET result_version_id = NULL "
        "WHERE tenant_id = :tid AND dataset_id = :did AND result_version_id = :vid",
        p,
    )
    counts.versions += int(
        bound.session.execute(
            text("SELECT mizan_purge_dataset_versions(:did, ARRAY[CAST(:vid AS uuid)])"),
            {"did": dataset_id, "vid": version_id},
        ).scalar_one()
        or 0
    )
    return counts


def purge_project_rows(bound: TenantBoundSession, project_id: UUID) -> CascadeCounts:
    """Delete every dataset of a project and all remaining project-scoped rows, then the project."""
    counts = CascadeCounts()
    tid = bound.tenant_context.tenant_id
    dataset_ids = [
        r[0]
        for r in bound.session.execute(
            text("SELECT id FROM dataset_metadata WHERE tenant_id = :tid AND project_id = :pid"),
            {"tid": tid, "pid": project_id},
        ).all()
    ]
    for dataset_id in dataset_ids:
        counts.merge(purge_dataset_rows(bound, dataset_id))

    run_ids = [
        r[0]
        for r in bound.session.execute(
            text("SELECT id FROM workflow_runs WHERE tenant_id = :tid AND project_id = :pid"),
            {"tid": tid, "pid": project_id},
        ).all()
    ]
    counts.merge(delete_workflow_run_rows(bound, run_ids))

    p = {"pid": project_id}
    # Rows keyed by project only (no dataset left to cascade through).
    counts.proposals += _exec(
        bound, "DELETE FROM execution_proposals WHERE tenant_id = :tid AND project_id = :pid", p
    )
    counts.kpis += _exec(
        bound, "DELETE FROM kpi_definitions WHERE tenant_id = :tid AND project_id = :pid", p
    )
    counts.dashboards += _exec(
        bound, "DELETE FROM dashboards WHERE tenant_id = :tid AND project_id = :pid", p
    )
    counts.reports += _exec(
        bound, "DELETE FROM final_reports WHERE tenant_id = :tid AND project_id = :pid", p
    )
    counts.memory_entries += _exec(
        bound,
        "DELETE FROM business_memory_entries WHERE tenant_id = :tid AND project_id = :pid",
        p,
    )
    counts.preprocessing_records += _exec(
        bound,
        "DELETE FROM preprocessing_operations_log WHERE tenant_id = :tid AND project_id = :pid",
        p,
    )
    counts.preprocessing_records += _exec(
        bound,
        "DELETE FROM preprocessing_recommendations WHERE tenant_id = :tid AND project_id = :pid",
        p,
    )
    counts.upload_sessions += _exec(
        bound,
        "DELETE FROM dataset_upload_sessions WHERE tenant_id = :tid AND project_id = :pid",
        p,
    )
    # data_sources / data_folders / data_lineage_edges cascade from projects (ON DELETE CASCADE).
    _exec(bound, "DELETE FROM projects WHERE tenant_id = :tid AND id = :pid", p)
    return counts
