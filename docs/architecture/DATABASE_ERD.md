# Database Entity-Relationship Diagram (Phase 02A)

```mermaid
erDiagram
    TENANTS ||--o{ WORKSPACES : "owns (RESTRICT)"
    TENANTS ||--o{ AUDIT_RECORDS : "scopes (RESTRICT)"
    WORKSPACES ||--o{ WORKSPACE_MEMBERSHIPS : "grants access (id, tenant_id)"
    WORKSPACES ||--o{ PROJECTS : "contains (id, tenant_id)"
    PROJECTS ||--o{ DATASET_METADATA : "owns (id, tenant_id)"
    DATASET_METADATA ||--o{ DATASET_VERSIONS : "snapshots (id, tenant_id)"

    TENANTS {
        uuid id PK
        varchar name
        varchar status "active | suspended | archived"
        timestamptz created_at
        timestamptz updated_at
    }

    WORKSPACES {
        uuid id PK
        uuid tenant_id FK
        varchar name
        timestamptz created_at
        timestamptz updated_at
    }

    WORKSPACE_MEMBERSHIPS {
        uuid id PK
        uuid tenant_id FK
        uuid workspace_id FK
        uuid user_id "Phase 02B users boundary"
        varchar role "owner | admin | analyst | viewer"
        timestamptz created_at
    }

    PROJECTS {
        uuid id PK
        uuid tenant_id FK
        uuid workspace_id FK
        varchar name
        text description
        varchar status "active | archived"
        timestamptz created_at
        timestamptz updated_at
    }

    DATASET_METADATA {
        uuid id PK
        uuid tenant_id FK
        uuid project_id FK
        varchar name
        varchar source_type "csv | xlsx | parquet | json | manual"
        varchar storage_key "nullable until Phase 02C"
        jsonb schema_metadata
        varchar status "registered | profiling | ready | failed | archived"
        timestamptz created_at
        timestamptz updated_at
    }

    DATASET_VERSIONS {
        uuid id PK
        uuid tenant_id FK
        uuid dataset_id FK
        int version_number
        jsonb schema_snapshot
        jsonb metadata_snapshot
        timestamptz created_at
    }

    AUDIT_RECORDS {
        uuid id PK
        uuid tenant_id FK
        uuid actor_id "nullable for system/agent"
        varchar actor_type "user | system | agent | admin"
        varchar action
        varchar resource_type
        varchar resource_id
        jsonb metadata
        varchar correlation_id
        timestamptz created_at
    }
```
