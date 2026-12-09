"""5% NumericGroundingGuardrail verifying agent numeric claims against deterministic stats."""

import re
from dataclasses import dataclass, field

from app.modules.eda.schemas import ExploratoryContextRead

_NUMBER_RE = re.compile(r"(?<![A-Za-z_])(-?\d[\d,]*(?:\.\d+)?)")


@dataclass(frozen=True, slots=True)
class GroundedClaimCheck:
    claim_number: float
    matched_reference: float | None
    relative_error: float | None
    grounded: bool


@dataclass(frozen=True, slots=True)
class NumericGroundingResult:
    passed: bool
    tolerance: float
    total_numbers_checked: int
    violations: list[str] = field(default_factory=list)
    checks: list[GroundedClaimCheck] = field(default_factory=list)


class NumericGroundingGuardrail:
    """Enforces <= 5% tolerance on numerical claims vs deterministic ExploratoryContext stats."""

    def __init__(self, *, tolerance: float = 0.05) -> None:
        self._tolerance = tolerance

    @property
    def tolerance(self) -> float:
        return self._tolerance

    def _collect_verified_numbers(self, context: ExploratoryContextRead) -> list[float]:
        refs: list[float] = [
            float(context.row_count),
            float(context.column_count),
            float(context.duplicate_row_count),
            float(context.version_number),
            float(len(context.pii_summary)),
        ]
        for kpi in context.kpi_candidates:
            refs.append(float(kpi.value))
        for pair in context.numeric_correlations:
            refs.append(float(pair.pearson_r))
            refs.append(abs(float(pair.pearson_r)))
        for col in context.columns:
            refs.extend(
                [
                    float(col.non_null_count),
                    float(col.null_count),
                    float(col.null_ratio),
                    float(round(col.null_ratio * 100.0, 2)),
                    float(col.unique_count),
                    float(col.outliers_iqr_count),
                ]
            )
            for metric in (col.mean, col.median, col.std, col.q25, col.q75):
                if metric is not None:
                    refs.append(float(metric))
            for bound in (col.min_value, col.max_value):
                if isinstance(bound, (int, float)):
                    refs.append(float(bound))
            for top in col.top_values:
                refs.append(float(top.count))
        return refs

    def validate_narrative(
        self,
        *,
        text: str,
        context: ExploratoryContextRead,
        extra_verified_numbers: list[float] | None = None,
    ) -> NumericGroundingResult:
        """Check numeric tokens in text against verified dataset metrics within tolerance."""
        refs = self._collect_verified_numbers(context)
        if extra_verified_numbers:
            refs.extend(float(v) for v in extra_verified_numbers)

        # Ignore common identifier prefixes like v1/v2 or 5% guardrail labels
        cleaned_text = re.sub(r"\bv\d+\b", "", text)
        raw_matches = _NUMBER_RE.findall(cleaned_text)

        checks: list[GroundedClaimCheck] = []
        violations: list[str] = []

        for raw in raw_matches:
            normalized = raw.replace(",", "")
            try:
                claimed = float(normalized)
            except ValueError:
                continue

            # Find closest deterministic reference value
            best_ref: float | None = None
            best_rel_err: float | None = None
            for ref in refs:
                denom = max(abs(ref), 1.0)
                rel_err = abs(claimed - ref) / denom
                if best_rel_err is None or rel_err < best_rel_err:
                    best_rel_err = rel_err
                    best_ref = ref

            is_grounded = best_rel_err is not None and best_rel_err <= self._tolerance
            checks.append(
                GroundedClaimCheck(
                    claim_number=claimed,
                    matched_reference=best_ref,
                    relative_error=round(best_rel_err, 6) if best_rel_err is not None else None,
                    grounded=is_grounded,
                )
            )
            if not is_grounded:
                dev_pct = (best_rel_err * 100.0) if best_rel_err is not None else 100.0
                violations.append(
                    f"Ungrounded numeric claim '{raw}' deviates by {dev_pct:.1f}% "
                    f"(nearest verified={best_ref}, max allowed={self._tolerance * 100:.0f}%)."
                )

        return NumericGroundingResult(
            passed=len(violations) == 0,
            tolerance=self._tolerance,
            total_numbers_checked=len(checks),
            violations=violations,
            checks=checks,
        )
