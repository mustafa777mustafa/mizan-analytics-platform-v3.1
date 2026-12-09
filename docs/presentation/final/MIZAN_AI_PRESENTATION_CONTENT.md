# Mizan AI — Complete 20-Slide Presentation Content & Technical Reference

**Template Preserved:** Uploaded DEPI / MCIT / eYouth PowerPoint (`13.333 in × 7.5 in`, DEPI colors `#047954`, `#0FAB7D`, `#336EA8`, `#D7B119`).  
**Total Slides:** 20 Slides across 7 Sections.

1. **Slide 1 — Cover:** Mizan AI, Intelligent Multi-Agent Data Analytics Platform, DEPI/MCIT/eYouth branding, Mizan emblem, presenter/institution/date placeholders.
2. **Slide 2 — Project Overview:** Vision, Mission, Problem (LLM hallucinations, PII leaks, unlogged mutations), Proposed Solution (deterministic Python + PII masking + 5% guardrail + PostgreSQL RLS).
3. **Slide 3 — Business Domains & Customer Segments:** Enterprises, SMBs, Data Analysts/Scientists, Researchers/Universities mapped to BI, Financial/Operational, Retail/Sales, and Academic domains.
4. **Slide 4 — Main Features & Value Proposition:** Ingestion & Profiling, 7-Stage Data Preparation, 12-Stage Intelligent Workflow (17 agents), Plotly Visualization & 12-Section Reports, Business Memory, Market Intelligence, `/platform-admin`.
5. **Slide 5 — Platform Interface & Wireframes:** Genuine screenshots (`01_landing_page.png`, `02_auth_dialog.png`, `04_workspace_home.png`, `05_workflow_projects.png`, `06_dashboards_view.png`).
6. **Slide 6 — User Journey & Workflow:** 9 implemented steps from Login -> Project -> Upload -> Inspect -> Prepare -> Workflow -> AI Agents -> Analyze -> Export.
7. **Slide 7 — Admin Center:** Live screenshot (`08_admin_center.png`), 6 navigation groups / 14 modules, implementation status & server-side RBAC.
8. **Slide 8 — High-Level System Architecture:** Graphviz architecture diagram (`arch_diagram.png`) & architectural boundaries.
9. **Slide 9 — Backend & Frontend Structure:** React 19 + TypeScript 5.7 SPA + FastAPI 0.165 (17 modules, Pydantic v2, SQLAlchemy 2.1, 19 Alembic migrations).
10. **Slide 10 — Database & Data Architecture:** Graphviz ER diagram (`er_diagram.png`) from SQLAlchemy models, `FORCE ROW LEVEL SECURITY`, `SECURITY DEFINER`, `DatasetVersion`, `audit_records`.
11. **Slide 11 — Infrastructure & Deployment:** Docker Compose diagram (`deploy_diagram.png`) from `docker-compose.yml` (`mizan-postgres`, `mizan-minio`, `mizan-backend`, `mizan-frontend`).
12. **Slide 12 — Multi-Agent Architecture:** Orchestration pipeline, least-privilege scope, `FORBIDDEN_AGENT_ACTIONS`, 17 verified roles (`registry.py`).
13. **Slide 13 — Agents, Tools & Responsibilities:** Structured 5-column table covering all 17 agents and their exact tools.
14. **Slide 14 — AI Tools, Libraries & Advanced Technologies:** Verified dependencies from `pyproject.toml` & `package.json` (explicitly noting `pydantic-ai` and `mini-llm` are not used).
15. **Slide 15 — LLM Integration & Intelligent Routing:** Hybrid routing diagram (`routing_diagram.png`), Groq active provider (`llama-3.3-70b-versatile`, `llama-3.1-8b-instant`), multi-key 60s cooldowns, `RuleNarrator` fallback.
16. **Slide 16 — Advanced Data Preparation:** Stage 1 combined ingestion/profiling + Stages 2–7 recommendation-driven cleaning, auto-detection, 3-tab preview, approval gateway.
17. **Slide 17 — Analytics, Visualization & Outputs:** Live screenshots (`06_dashboards_view.png`, `07_reports_view.png`), 10+ chart types, dashboard publishing/filters, 12-section reports (MD, HTML, JSON, CSV).
18. **Slide 18 — Future Roadmap & Planned Enhancements:** Short-term, Medium-term, Long-term roadmap distinguishing Existing, In-Progress, and Proposed items.
19. **Slide 19 — Project Team:** Exactly 6 team member positions in a 3×2 grid with clearly marked placeholders.
20. **Slide 20 — Conclusion & Thank You:** Summary of verified deliverables, Q&A, and contact placeholder.
