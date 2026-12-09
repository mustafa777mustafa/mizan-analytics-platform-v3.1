# AI Models & Routing Architecture

**Verification Sources:** `backend/app/core/config.py`, `backend/app/modules/agents/routing/catalog.py`, `backend/app/modules/agents/routing/hybrid_router.py`, `backend/app/modules/agents/routing/key_manager.py`, `backend/tests/test_groq_multi_key_routing_dspy.py`  
**Verification Date:** 2026-12-02

---

## Executive Summary

Mizan Analytics uses a **Hybrid Routing Strategy** (`MIZAN_ROUTING_MODE=hybrid`) combining Mizan's deterministic policy/capability/budget guardrails with the open-source MIT `litellm.Router` (`litellm==1.111.1`). For the first release, **Groq is the only enabled AI provider** (`AI_PROVIDER=groq`, `GROQ_ENABLED=true`), backed by **multi-key fallback and cooldown management** (`GroqKeyManager`).

Other providers (`grok`, `openai`, `anthropic`, `gemini`) exist as configuration literals or future placeholders (`xai_*`) and are **explicitly blocked** by `HybridAIRouter` unless authorized.

---

## Verified Model Configuration Reference

| Parameter | Description | Actual Verified Value | Source | Status |
|---|---|---|---|---|
| **Active Provider** | First-release LLM provider | `groq` (`https://api.groq.com/openai/v1`) | `core/config.py` | `IMPLEMENTED AND VERIFIED` |
| **Routing Mode** | Model selection strategy | `hybrid` (choices: `hybrid`, `deterministic`, `litellm`) | `core/config.py` (`mizan_routing_mode`) | `IMPLEMENTED AND VERIFIED` |
| **Routing Policy** | Candidate ordering policy | `balanced` (choices: `balanced`, `fast`, `quality`) | `core/config.py` (`mizan_routing_policy`) | `IMPLEMENTED AND VERIFIED` |
| **Default Model ID** | Primary Groq model | `llama-3.3-70b-versatile` | `core/config.py`, `routing/catalog.py` | `IMPLEMENTED AND VERIFIED` |
| **Secondary Catalog Model** | Fast/lightweight Groq model | `llama-3.1-8b-instant` | `routing/catalog.py` | `IMPLEMENTED AND VERIFIED` |
| **Context Window** | Catalog model context window | `131072` tokens (both catalog models) | `routing/catalog.py` | `IMPLEMENTED AND VERIFIED` |
| **Max Output Tokens** | Catalog output cap | `32768` (`llama-3.3-70b-versatile`), `8192` (`llama-3.1-8b-instant`) | `routing/catalog.py` | `IMPLEMENTED AND VERIFIED` |
| **Temperature** | Generation randomness | `0.1` (`llm_temperature` in `config.py`), `0.2` (`ModelCatalogEntry.temperature`) | `core/config.py`, `routing/catalog.py` | `IMPLEMENTED AND VERIFIED` |
| **Request Timeout** | HTTP timeout per LLM call | `60` seconds (`ai_request_timeout`, range `5..300`) | `core/config.py`, `routing/catalog.py` | `IMPLEMENTED AND VERIFIED` |
| **Max Retries** | Retries on transient errors | `2` (`mizan_max_retries` / `ai_max_retries`, range `0..5`) | `core/config.py` | `IMPLEMENTED AND VERIFIED` |
| **Key Cooldown** | Cooldown after rate-limit/error | `60` seconds (`mizan_key_cooldown_seconds`, range `5..3600`) | `core/config.py`, `key_manager.py` | `IMPLEMENTED AND VERIFIED` |
| **Tenant Token Budget** | Per-tenant token ceiling | `500000` (`mizan_budget_max_tokens_per_tenant`) | `core/config.py`, `hybrid_router.py` | `IMPLEMENTED AND VERIFIED` |
| **Numeric Grounding Tolerance** | Max allowed numeric drift | `0.05` (5%, `numeric_grounding_tolerance`) | `core/config.py` | `IMPLEMENTED AND VERIFIED` |

> **Security Note:** API keys are loaded via `GROQ_API_KEYS` (`SecretStr` in `Settings`), masked as `abcd...wxyz` in `GroqKeyStatusRead`, and never exposed in logs or API responses.

---

## Hybrid Routing & Multi-Key Fallback Flow

```mermaid
flowchart TD
    Req["Agent Request (tenant_id, task_category, preferred_model_id)"] --> Budget{"Tenant Tokens < 500,000?"}
    Budget -- "No" --> Err429["429 Rate/Budget Limit"]
    Budget -- "Yes" --> Filter["ModelCatalogRegistry.filter_eligible_models()"]
    Filter --> Sel{"Routing Mode"}
    Sel -- "deterministic" --> Top["Pick top candidate"]
    Sel -- "hybrid / litellm" --> Lite["litellm.Router.get_available_deployment()"]
    Top --> KeyLoop["GroqKeyManager: pick healthy non-cooldown key"]
    Lite --> KeyLoop
    KeyLoop --> Call["GroqProviderClient HTTP POST /chat/completions"]
    Call -- "200 OK" --> Telemetry["Record success + token usage + latency"]
    Call -- "401/429/5xx" --> Cooldown["Mark key cooldown (60s) & fallback to next healthy key"]
    Cooldown --> KeyLoop
```

1. **Deterministic Fallback:** When no Groq keys are configured or all keys fail/cool down, `AgentOrchestrationService` falls back cleanly to deterministic `RuleNarrator` outputs grounded in `ExploratoryContextRead`, never fabricating numbers.
2. **Runtime Key Rotation:** Platform admins can inspect masked key health, add keys, enable/disable keys, and test routing via `/api/v1/admin/ai/*` (`backend/app/modules/admin/ai_router.py`).
