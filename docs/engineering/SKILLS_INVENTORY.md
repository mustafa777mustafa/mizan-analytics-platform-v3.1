# Antigravity Skills Inventory — Phase 00

**Audit Date:** 2026-11-28
**Discovery Scope:** Workspace-local (`.agents/skills`), User Global (`~/.agents/skills`, `~/.gemini/config/skills`), Built-in (`~/.gemini/antigravity/builtin/skills`), and Active Session Root.
**Policy:** No new Skills were installed during this audit.

---

## 1. Workspace-Local Skills (`/media/mustafa/New Volume/projects/.agents/skills/`)

Total verified: **43 skills** (31 tracked in `/media/mustafa/New Volume/projects/skills-lock.json` plus 12 additional local skills in `.agents/skills/`).

### A. Architecture, Modeling, Planning & Engineering Quality
| Skill | Path | Primary Purpose |
| --- | --- | --- |
| `codebase-design` | `/media/mustafa/New Volume/projects/.agents/skills/codebase-design/SKILL.md` | Deep-module design vocabulary (module, interface, depth, seam, adapter, leverage, locality) & testability principles |
| `domain-modeling` | `/media/mustafa/New Volume/projects/.agents/skills/domain-modeling/SKILL.md` | Active domain glossary (`GLOSSARY.md`) and ADR (`docs/adr/`) discipline |
| `improve-codebase-architecture` | `/media/mustafa/New Volume/projects/.agents/skills/improve-codebase-architecture/SKILL.md` | Scan for shallow modules / friction and propose deepening opportunities |
| `code-review` | `/media/mustafa/New Volume/projects/.agents/skills/code-review/SKILL.md` | Two-axis review (Standards + Spec) against a fixed git point with Fowler smell baseline |
| `tdd` | `/media/mustafa/New Volume/projects/.agents/skills/tdd/SKILL.md` | Vertical-slice red-green-refactor loop at pre-agreed seams |
| `to-spec` | `/media/mustafa/New Volume/projects/.agents/skills/to-spec/SKILL.md` | Synthesize context into a structured feature specification |
| `to-tickets` | `/media/mustafa/New Volume/projects/.agents/skills/to-tickets/SKILL.md` | Break plans/specs into tracer-bullet vertical-slice tickets with blocking edges |
| `diagnosing-bugs` | `/media/mustafa/New Volume/projects/.agents/skills/diagnosing-bugs/SKILL.md` | Red-capable feedback-loop debugging, minimization, falsifiable hypotheses, regression tests |
| `grill-me` | `/media/mustafa/New Volume/projects/.agents/skills/grill-me/SKILL.md` | Design/plan interview loop |
| `setup-matt-pocock-skills` | `/media/mustafa/New Volume/projects/.agents/skills/setup-matt-pocock-skills/SKILL.md` | Configure repo issue tracker, domain docs layout, and engineering skills metadata |

### B. UI/UX Design, Frontend Engineering, Design Systems & Styling
| Skill | Path | Primary Purpose |
| --- | --- | --- |
| `ui-ux-pro-max` | `/media/mustafa/New Volume/projects/.agents/skills/ui-ux-pro-max/SKILL.md` | Searchable design system generator (`scripts/search.py`), styles, palettes, typography, charts, UX & stack rules |
| `impeccable` | `/media/mustafa/New Volume/projects/.agents/skills/impeccable/SKILL.md` | Mode-aware UI craft (`Persuade`, `Operate`, `Read`, `Experience`), `PRODUCT.md`/`DESIGN.md`, polish/audit/harden playbooks |
| `design-taste-frontend` | `/media/mustafa/New Volume/projects/.agents/skills/design-taste-frontend/SKILL.md` | Anti-slop art direction (`draw.mjs`, `lint.mjs`, `inspect.mjs`) and dedicated app-screen discipline (`references/app-screens.md`) |
| `frontend-design` | `/media/mustafa/New Volume/projects/.agents/skills/frontend-design/SKILL.md` | Studio-grade visual direction, typography, layout planning, and anti-template craft |
| `frontend-ui-engineering` | `/media/mustafa/New Volume/projects/.agents/skills/frontend-ui-engineering/SKILL.md` | Production React component architecture, state patterns, WCAG 2.1 AA, responsive breakpoints, skeletons/empty/error states |
| `ui-styling` | `/media/mustafa/New Volume/projects/.agents/skills/ui-styling/SKILL.md` | `shadcn/ui` + Radix + Tailwind CSS component, theming, accessibility, and utility patterns |
| `design-system` | `/media/mustafa/New Volume/projects/.agents/skills/design-system/SKILL.md` | Three-layer token architecture (primitive -> semantic -> component) and token validation |
| `web-design-guidelines` | `/media/mustafa/New Volume/projects/.agents/skills/web-design-guidelines/SKILL.md` | Web Interface Guidelines compliance review checklist |
| `pick-ui-library` | `/media/mustafa/New Volume/projects/.agents/skills/pick-ui-library/SKILL.md` | Opinionated library picker (dnd-kit, Sonner, Virtuoso, zustand, clsx, cva, etc.) |
| `emil-design-eng` | `/media/mustafa/New Volume/projects/.agents/skills/emil-design-eng/SKILL.md` | Interaction polish, custom easings, reduced-motion, responsive press states, UI review tables |
| `brand` | `/media/mustafa/New Volume/projects/.agents/skills/brand/SKILL.md` | Brand identity, voice framework, visual guidelines, and token syncing |
| `design` | `/media/mustafa/New Volume/projects/.agents/skills/design/SKILL.md` | Unified design router (brand, tokens, UI styling, icons, banners, slides) |

### C. Specialized Motion, Native, Presentation & Domain Skills (Present in `.agents/skills/`)
- Motion / Animation: `animate`, `animate-expo`, `animation-performance`, `animation-vocabulary`, `find-animation-opportunities`, `improve-animations`, `remove-animations`, `review-animations`, `ask-sonner`, `break-ui`, `prototype`
- Native / Platform / Media: `apple-design`, `mobile-native`, `write-swift`, `banner-design`, `slides`
- Reverse Engineering / Graphify duplicates in workspace `.agents/skills/`: `graphify` (Wait: note `rea-*` and `reverse-engineer-anything` are present in `.agents/skills/`, `graphify` is in `~/.gemini/config/skills/`).

---

## 2. User-Global & Antigravity Config Skills

| Skill | Location | Relevant? |
| --- | --- | --- |
| `find-skills` | `/home/mustafa/.agents/skills/find-skills/SKILL.md` | Reference only (do not install new skills without approval) |
| `graphify` | `/home/mustafa/.gemini/config/skills/graphify/SKILL.md` | Optional later for knowledge graph queries on mature codebase |
| `rea-tool-design` | `/home/mustafa/.gemini/config/skills/rea-tool-design/SKILL.md` | Not applicable (REA binary-analysis tool development) |
| `rea-analysis-optimization` | `/home/mustafa/.gemini/config/skills/rea-analysis-optimization/SKILL.md` | Not applicable (REA providers) |
| `rea-changelog-update` | `/home/mustafa/.gemini/config/skills/rea-changelog-update/SKILL.md` | Not applicable (REA releases) |
| `rea-ci-tests-audit` | `/home/mustafa/.gemini/config/skills/rea-ci-tests-audit/SKILL.md` | Not applicable (REA CI suite) |
| `reverse-engineer-anything` | `/home/mustafa/.gemini/config/skills/reverse-engineer-anything/SKILL.md` | Not applicable (greenfield rebuild; skip REA for source repos) |

---

## 3. Built-in Antigravity Skills (`/home/mustafa/.gemini/antigravity/builtin/skills/`)

Verified 18 folders on disk (`agy-customizations`, `antigravity_guide`, `automation`, `conversations`, `generative_ui`, `mcp-app-development`, `migrate-agent-settings`, `migrate-workflows`, `native_swarm`, `permissioned-github`, `plugin`, `run-workflow`, `swarm_monitor`, `swarm_narrator`, `swarm_pane`, `ui-plugin-navigation`, etc.). None replace the domain/UI/architecture skills above for Phase 00–01.

---

## 4. Candidate Gaps Identified (Without Installing)

Comparing against the project's prioritized domains:
1. **Backend / Python / FastAPI / CrewAI / SQLAlchemy+Alembic Skill:** Not installed. Recommended gap to evaluate later (e.g., FastAPI + Pydantic v2 + PostgreSQL/Alembic engineering skill).
2. **Application Security / OWASP / Auth & Python Sandbox Hardening Skill:** Not installed. Critical for later phases (AST validation, tenant isolation, RBAC, admin audit gates, S3 presigned access).
3. **Lighthouse / Web Performance Audit Tooling:** No dedicated skill and `lighthouse` CLI is not installed on host.
4. **Arabic / RTL Bi-Directional UI Engineering Skill:** Not installed as a standalone skill; must be enforced explicitly via `i18next` + logical CSS properties (`ms-*`, `me-*`, `ps-*`, `pe-*`, `dir="rtl"|"ltr"`).
