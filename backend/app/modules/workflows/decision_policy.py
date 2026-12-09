"""Intelligent assistant decision modes and multi-level policy precedence engine."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

DecisionMode = Literal["advisor", "human_approval", "autonomous", "manual", "guided"]
CanonicalDecisionMode = Literal["advisor", "human_approval", "autonomous", "manual"]
PolicyScope = Literal["project", "session", "stage", "operation"]

CANONICAL_MODE_MAP: dict[str, CanonicalDecisionMode] = {
    "advisor": "advisor",
    "human_approval": "human_approval",
    "guided": "human_approval",
    "autonomous": "autonomous",
    "manual": "manual",
}

VALID_DECISION_MODES: frozenset[str] = frozenset(CANONICAL_MODE_MAP.keys())


class PolicyOverrideConfig(BaseModel):
    """Structured decision-policy configuration stored at project or workflow-session level."""

    model_config = ConfigDict(extra="forbid")

    default_mode: DecisionMode | None = None
    allow_destructive_autonomous: bool = False
    stage_overrides: dict[str, DecisionMode] = Field(default_factory=dict)
    operation_overrides: dict[str, DecisionMode] = Field(default_factory=dict)


class ResolvedDecisionPolicy(BaseModel):
    """Result of evaluating policy precedence across project, session, stage, and operation."""

    raw_mode: DecisionMode
    canonical_mode: CanonicalDecisionMode
    resolved_from: PolicyScope | Literal["system_default"]
    ai_recommends: bool
    auto_execute_safe: bool
    auto_execute_destructive: bool
    requires_explicit_approval: bool
    allow_autonomous_decision: bool
    is_destructive: bool
    reason: str


class PolicyConflictError(ValueError):
    """Raised when a requested policy hierarchy contains conflicting or unsafe settings."""


def normalize_decision_mode(mode: str | None) -> CanonicalDecisionMode:
    """Map any valid mode string (including legacy 'guided') to a canonical decision mode."""
    if mode is None:
        return "human_approval"
    normalized = CANONICAL_MODE_MAP.get(mode.strip().lower())
    if normalized is None:
        raise PolicyConflictError(f"Unsupported decision mode: {mode!r}")
    return normalized


def parse_policy_config(raw: dict[str, Any] | None) -> PolicyOverrideConfig:
    """Safely parse a JSONB policy_config dict into PolicyOverrideConfig."""
    if not raw:
        return PolicyOverrideConfig()
    return PolicyOverrideConfig.model_validate(raw)


def validate_policy_hierarchy(
    *,
    project_policy: PolicyOverrideConfig | None = None,
    session_policy: PolicyOverrideConfig | None = None,
) -> None:
    """Prevent conflicting policy configurations across project and session levels."""
    proj = project_policy or PolicyOverrideConfig()
    sess = session_policy or PolicyOverrideConfig()

    for label, cfg in (("project", proj), ("session", sess)):
        if cfg.default_mode is not None and cfg.default_mode not in VALID_DECISION_MODES:
            raise PolicyConflictError(f"Invalid {label} default_mode: {cfg.default_mode!r}")
        for stage_key, mode in cfg.stage_overrides.items():
            if mode not in VALID_DECISION_MODES:
                raise PolicyConflictError(f"Invalid {label} stage override for {stage_key}: {mode!r}")
            try:
                stage_num = int(stage_key)
            except ValueError as exc:
                raise PolicyConflictError(
                    f"Stage override key must be stage number 1..12, got {stage_key!r}"
                ) from exc
            if stage_num < 1 or stage_num > 12:
                raise PolicyConflictError(
                    f"Stage override key out of range 1..12: {stage_num}"
                )
        for op_key, mode in cfg.operation_overrides.items():
            if not op_key.strip():
                raise PolicyConflictError(f"Empty operation key in {label} operation_overrides")
            if mode not in VALID_DECISION_MODES:
                raise PolicyConflictError(f"Invalid {label} operation override for {op_key}: {mode!r}")

    # Conflict check: Manual session/project cannot simultaneously enable allow_destructive_autonomous
    if proj.default_mode == "manual" and proj.allow_destructive_autonomous:
        raise PolicyConflictError(
            "Project policy conflict: 'manual' mode cannot enable allow_destructive_autonomous."
        )
    if sess.default_mode == "manual" and sess.allow_destructive_autonomous:
        raise PolicyConflictError(
            "Session policy conflict: 'manual' mode cannot enable allow_destructive_autonomous."
        )
    if (
        proj.default_mode == "manual"
        and sess.default_mode is None
        and any(CANONICAL_MODE_MAP[m] == "autonomous" for m in sess.operation_overrides.values())
    ):
        raise PolicyConflictError(
            "Policy conflict: session operation override cannot set 'autonomous' when project is locked to 'manual' without session mode override."
        )


def resolve_effective_policy(
    *,
    project_policy: dict[str, Any] | PolicyOverrideConfig | None = None,
    session_policy: dict[str, Any] | PolicyOverrideConfig | None = None,
    session_mode: str | None = None,
    stage_number: int | None = None,
    operation_key: str | None = None,
    is_destructive: bool = False,
) -> ResolvedDecisionPolicy:
    """Resolve effective decision policy using precedence:
    operation > stage > session > project > system_default.
    """
    proj = (
        project_policy
        if isinstance(project_policy, PolicyOverrideConfig)
        else parse_policy_config(project_policy)
    )
    sess = (
        session_policy
        if isinstance(session_policy, PolicyOverrideConfig)
        else parse_policy_config(session_policy)
    )
    validate_policy_hierarchy(project_policy=proj, session_policy=sess)

    raw_mode: DecisionMode = "human_approval"
    resolved_from: PolicyScope | Literal["system_default"] = "system_default"

    if proj.default_mode is not None:
        raw_mode = proj.default_mode
        resolved_from = "project"

    effective_session_mode = sess.default_mode or session_mode
    if effective_session_mode is not None:
        raw_mode = effective_session_mode  # type: ignore[assignment]
        resolved_from = "session"

    if stage_number is not None:
        stage_key = str(stage_number)
        if stage_key in proj.stage_overrides:
            raw_mode = proj.stage_overrides[stage_key]
            resolved_from = "stage"
        if stage_key in sess.stage_overrides:
            raw_mode = sess.stage_overrides[stage_key]
            resolved_from = "stage"

    if operation_key is not None:
        if operation_key in proj.operation_overrides:
            raw_mode = proj.operation_overrides[operation_key]
            resolved_from = "operation"
        if operation_key in sess.operation_overrides:
            raw_mode = sess.operation_overrides[operation_key]
            resolved_from = "operation"

    canonical = normalize_decision_mode(raw_mode)
    allow_destructive_auto = bool(
        sess.allow_destructive_autonomous or proj.allow_destructive_autonomous
    )

    if canonical == "manual":
        return ResolvedDecisionPolicy(
            raw_mode=raw_mode,
            canonical_mode="manual",
            resolved_from=resolved_from,
            ai_recommends=False,
            auto_execute_safe=False,
            auto_execute_destructive=False,
            requires_explicit_approval=False,
            allow_autonomous_decision=False,
            is_destructive=is_destructive,
            reason="Manual mode: user selects operation and parameters; no autonomous decisions.",
        )

    if canonical == "advisor":
        return ResolvedDecisionPolicy(
            raw_mode=raw_mode,
            canonical_mode="advisor",
            resolved_from=resolved_from,
            ai_recommends=True,
            auto_execute_safe=False,
            auto_execute_destructive=False,
            requires_explicit_approval=True,
            allow_autonomous_decision=False,
            is_destructive=is_destructive,
            reason="Advisor mode: AI analyzes and recommends; user decides execute, modify, reject, or skip.",
        )

    if canonical == "human_approval":
        return ResolvedDecisionPolicy(
            raw_mode=raw_mode,
            canonical_mode="human_approval",
            resolved_from=resolved_from,
            ai_recommends=True,
            auto_execute_safe=False,
            auto_execute_destructive=False,
            requires_explicit_approval=True,
            allow_autonomous_decision=False,
            is_destructive=is_destructive,
            reason="Human Approval mode: AI prepares an execution plan; execution requires explicit approval.",
        )

    # canonical == "autonomous"
    if is_destructive and not allow_destructive_auto:
        return ResolvedDecisionPolicy(
            raw_mode=raw_mode,
            canonical_mode="autonomous",
            resolved_from=resolved_from,
            ai_recommends=True,
            auto_execute_safe=True,
            auto_execute_destructive=False,
            requires_explicit_approval=True,
            allow_autonomous_decision=True,
            is_destructive=True,
            reason="Autonomous mode safety gate: destructive/sensitive operation requires explicit human approval.",
        )

    return ResolvedDecisionPolicy(
        raw_mode=raw_mode,
        canonical_mode="autonomous",
        resolved_from=resolved_from,
        ai_recommends=True,
        auto_execute_safe=True,
        auto_execute_destructive=allow_destructive_auto,
        requires_explicit_approval=False,
        allow_autonomous_decision=True,
        is_destructive=is_destructive,
        reason="Autonomous mode: AI selects and executes permitted non-destructive operations.",
    )
