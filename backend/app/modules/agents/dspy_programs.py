"""DSPy 3.5.0 structured modules routed strictly through Mizan HybridAIRouter."""

from typing import Any

import dspy
from dspy._vendor.lm15.types import Message, Response, TextPart, Usage

from app.modules.agents.routing.catalog import TaskCategory
from app.modules.agents.routing.hybrid_router import HybridAIRouter


class _MizanDSPyEngine:
    """DSPy 3.5.0 Engine adapter routing every LM completion through Mizan HybridAIRouter."""

    def __init__(
        self,
        *,
        router: HybridAIRouter,
        tenant_id: str,
        agent_id: str,
        task_category: TaskCategory,
    ) -> None:
        self._router = router
        self._tenant_id = tenant_id
        self._agent_id = agent_id
        self._task_category = task_category

    def complete(self, request: Any) -> Response:
        sys_parts: list[str] = []
        usr_parts: list[str] = []
        for msg in getattr(request, "messages", ()) or ():
            text = msg.text or "\n".join(
                getattr(p, "text", "") for p in getattr(msg, "parts", ()) if getattr(p, "text", "")
            )
            if msg.role == "system":
                sys_parts.append(text)
            else:
                usr_parts.append(text)
        if getattr(request, "prompt", None):
            usr_parts.append(str(request.prompt))

        resp, _meta = self._router.execute(
            tenant_id=self._tenant_id,
            agent_id=self._agent_id,
            task_category=self._task_category,
            system_prompt="\n".join(sys_parts) or "You are Mizan Analytics DSPy module.",
            user_prompt="\n".join(usr_parts),
        )
        return Response(
            id=None,
            model=resp.model,
            message=Message(role="assistant", parts=(TextPart(text=resp.content),)),
            finish_reason="stop",
            usage=Usage(
                input_tokens=resp.usage.prompt_tokens,
                output_tokens=resp.usage.completion_tokens,
                total_tokens=resp.usage.total_tokens,
            ),
        )


class MizanRoutedLM(dspy.BaseLM):
    """Custom DSPy LM gateway routing all calls through Mizan HybridAIRouter."""

    def __init__(
        self,
        *,
        router: HybridAIRouter,
        tenant_id: str,
        agent_id: str = "dspy_program",
        task_category: TaskCategory = "business_interpretation",
    ) -> None:
        engine = _MizanDSPyEngine(
            router=router,
            tenant_id=tenant_id,
            agent_id=agent_id,
            task_category=task_category,
        )
        super().__init__(model=f"groq/{router.catalog.default_model_id}", engine=engine)


class DomainClassificationSignature(dspy.Signature):
    """Classify a tabular dataset's business domain from its column names."""

    columns_summary: str = dspy.InputField(desc="Comma-separated column names and sample types")
    domain: str = dspy.OutputField(
        desc="One of: sales, finance, customers, inventory, hr, operations, marketing, general"
    )
    rationale: str = dspy.OutputField(desc="Concise explanation of the domain classification")


class BusinessInterpretationSignature(dspy.Signature):
    """Interpret verified PII-masked dataset statistics into bilingual summaries."""

    verified_context_json: str = dspy.InputField(desc="Verified PII-masked JSON statistics")
    question: str = dspy.InputField(desc="Analyst business question")
    summary_ar: str = dspy.OutputField(desc="Grounded Arabic executive summary")
    summary_en: str = dspy.OutputField(desc="Grounded English executive summary")


class DatasetDomainClassifier(dspy.Module):
    """DSPy classification module routed to fast Groq inference."""

    def __init__(self) -> None:
        super().__init__()
        self.predict = dspy.Predict(DomainClassificationSignature)

    def forward(self, columns_summary: str) -> dspy.Prediction:
        return self.predict(columns_summary=columns_summary)


class BusinessInsightInterpreter(dspy.Module):
    """DSPy interpretation module routed to balanced/quality Groq inference."""

    def __init__(self) -> None:
        super().__init__()
        self.predict = dspy.Predict(BusinessInterpretationSignature)

    def forward(self, verified_context_json: str, question: str) -> dspy.Prediction:
        return self.predict(verified_context_json=verified_context_json, question=question)


SYNTHETIC_DOMAIN_EVAL_SET: list[tuple[str, str]] = [
    ("order_id, order_date, product, sales_revenue, quantity, region", "sales"),
    ("invoice_id, ledger_account, cost, profit, tax, budget", "finance"),
    ("customer_id, segment, churn_risk, retention_score, tier", "customers"),
    ("sku, warehouse, stock_on_hand, reorder_level, supplier", "inventory"),
]


def evaluate_domain_classifier_baseline(
    *,
    router: HybridAIRouter,
    tenant_id: str = "eval-baseline",
    promotion_threshold: float = 0.75,
) -> dict[str, Any]:
    """Run controlled offline evaluation on synthetic examples with explicit promotion gate."""
    lm = MizanRoutedLM(
        router=router,
        tenant_id=tenant_id,
        agent_id="dspy_eval",
        task_category="classification",
    )
    classifier = DatasetDomainClassifier()
    correct = 0
    total = len(SYNTHETIC_DOMAIN_EVAL_SET)
    with dspy.context(lm=lm):
        for cols, expected in SYNTHETIC_DOMAIN_EVAL_SET:
            pred = classifier(columns_summary=cols)
            if str(getattr(pred, "domain", "")).strip().lower() == expected:
                correct += 1
    accuracy = round(correct / total, 4) if total > 0 else 0.0
    return {
        "dataset_version": "synthetic_domain_v1",
        "total_examples": total,
        "correct": correct,
        "accuracy": accuracy,
        "promotion_threshold": promotion_threshold,
        "promoted": accuracy >= promotion_threshold,
    }
