# Roadmap & Future Capabilities

All items listed here are **`PLANNED / PROPOSED`** and must not be represented as currently implemented.

---

## Prioritized Post-MVP Roadmap

| Category | Proposed Enhancement | Priority | Dependency |
|---|---|---|---|
| **Exports & Reporting** | Native server-side PDF & PowerPoint (`.pptx`) export rendering | High | Existing `FinalReportModel` 12-section JSON |
| **Scalability** | Asynchronous worker queue (Celery/ARQ/Redis) for multi-million-row ingestion & profiling | High | Current synchronous `EdaService` |
| **Connectors** | Live OAuth2 SaaS connectors & cloud data warehouse drivers (Snowflake, BigQuery, Redshift) | Medium | Existing `modules/sources/` connector interface |
| **AI Providers** | Optional multi-provider activation (OpenAI, Anthropic, Gemini, xAI) behind `HybridAIRouter` | Medium | Explicit authorization & provider adapters |
| **Dashboarding** | Drag-and-drop grid layout persistence & scheduled dashboard email digests | Medium | Existing `dashboards` versioned widget JSON |
| **Security & Compliance** | External penetration testing, formal SOC 2 / ISO 27001 readiness audit, SSO/SAML | Medium | Current Argon2id + RLS + CSRF baseline |
| **Observability** | OpenTelemetry distributed tracing & external Prometheus/Grafana stack | Low | Current `structlog` + `/api/v1/metrics` |
