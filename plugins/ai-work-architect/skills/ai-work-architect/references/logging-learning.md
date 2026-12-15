# Execution Logging, Reconciliation, and Learning

[English](logging-learning.md) | [Italiano](../docs/it/references/logging-learning.md)

## What Every Substantial Use Records

Minimum compact sequence (never store secrets or raw sensitive text):

1. `run.started` (or `plan_id` / `planned_steps` inside `run.recommended`)
2. `run.recommended` (recommended shape, `reconciliation_level`, `budget_timing`, `prior_lessons_consulted`, and per-step `strategy_budget`)
3. `run.execution` (actual resource/configuration executed, per-unit `strategy_outcome`, `economic_comparison`, and `missed_opportunities`; split from rerouting)
4. `run.rerouted` (strategy/resource revision with `reroute_reason`, `previous_strategy`/`new_strategy`, and `trigger_signal` when applicable)
5. `run.closed` (outcome, actual configuration, verification results, and reconciliation vs plan)

Use `run.started` metadata (`persistence_policy`: `FULL` | `EXCEPTION_OR_MILESTONE` | `NONE_OBSERVED`) to match persistence scope: full trace on substantial runs, lightweight exception/milestone trace on validated recurring Fast-Paths, and explicit `DEGRADED` notice if authorized writes cannot proceed.

## Reconciliation Conventions (`SUMMARY` vs `STEP_RECONCILED`)

Keep original budget data immutable. At closure:

- **`SUMMARY` (`relation_to_plan: "SUMMARY_UNLINKED"`)**: Use on direct tasks or runs without a structured `planned_steps` plan; avoid inventing `1:1` links to nonexistent steps.
- **`STEP_RECONCILED`**: Link `reconciles_plan_id` to `plan_id` and `executed_units[].exec_id` back to `planned_steps[].step_id` via `linked_step_ids[]`, setting explicit `relation_to_plan`:
  - `1:1`, `1:N_split`, `N:1_merged`, `N:M_restructured`, `ADDED_UNPLANNED`, `REPLACED`, `REWORK`.
- Record dropped steps in `removed_step_ids[]` and mark telemetry fields explicitly with provenance (`MEASURED`, `ESTIMATED`, `INFERRED`, `UNAVAILABLE`) without summing overlapping aggregates twice or inventing currency values without a verified tariff.

## Cross-Cutting Lesson Extraction and Retrieval

Before closing, check for reusable observations (only when warranted, never mandatory on every run): convenient delegations, failed delegations, justified non-delegations (`DIRECT`), effective batchings, efficient checks, observed resource/environment limits, or reusable deterministic shortcuts.

Write structured notes (`pattern.observed`, `skill.observed`, `capability.observed`):

```text
applies_when: <conditions or task/runtime context>; scope: session|environment|device; observed: <what happened>; solution: <what worked>; avoid: <what wasted resources or failed>; evidence: <artifact, check, or command>
```

Keep attribution distinct: header `(device_id, environment_id)` shows who recorded the observation; `--environment-key` scopes where it applies. Never auto-promote a single session observation into an absolute rule.

### Retrieval Safeguards (`query-context`)

Query before loading raw Vault files:

- `--query "<text>"` searches `pattern_id`, `summary`, `notes`, `applies_when`, and `environment_key` across families so cross-cutting lessons are not missed by exact `task_family` filters.
- `environment_lessons` groups observations by `(kind, pattern_id/skill_id, environment_key)` and flags `distinct_conditions_or_conflicts` / `has_conflicting_outcomes` instead of overwriting failures with a later success under different conditions. Lessons marked `SUPERSEDED`, `OBSOLETE`, `STALE`, or `REVOKED` (or `metrics.superseded=true` / `superseded_by`) are excluded from active `environment_lessons` (listed in `excluded_superseded_lessons`) unless `--include-superseded` is passed, and active `prior_lessons_consulted` citations of retracted or superseded events fail reconciliation.
- `evaluative_run_counts` separates `verified_positive_outcomes` (`VERIFIED` and `SUMMARY_VERIFIED` only), `historical_unverified_positive_outcomes` (legacy runs lacking reconciliation/verification evidence keep positive historical counts without claiming full verification), `partial_positive_outcomes`, `telemetry_verified_positive_outcomes` (economic telemetry separately from execution verification), `inconsistent_reconciliation_outcomes` (excluded from positive proof), `negative_or_rework_outcomes` (`FAILED`, `MAJOR_CORRECTION`, `REROUTED`), and `non_evaluative_closed` (`OUTCOME_UNKNOWN`, `ABANDONED`). `indicative_sample_maturity` (`verified_positive_outcomes >= 3`) and `economic_evidence_maturity` (`telemetry_verified_positive_outcomes >= 3`) are indicative cues—never automatic overrides—while `has_precautionary_negative_signal` highlights strong verified failures or inconsistencies for scoped precautionary suspension.

## Outcome Statuses

- `FIRST_PASS_ACCEPTED`, `MINOR_CORRECTION`, `MAJOR_CORRECTION`, `REROUTED`, `FAILED`, `ABANDONED`, `OUTCOME_UNKNOWN`, `PENDING`.

## Separate Dimensions, Multi-Event Preservation & Explicit Acceptance (`R1`)

Keep execution, output production, delivery, technical verification, behavioral signals, and human acceptance distinct across `run.execution`, `run.closed`, `pattern.observed`, `skill.observed`, and `capability.observed`:

1. **Process Execution** (`execution_status`: `COMPLETED` | `PARTIAL` | `FAILED` | `NOT_EXECUTED`, never inferred solely from tool usage or unit presence).
2. **Output Production** (`output_status`: `PRODUCED` | `PARTIAL` | `NOT_PRODUCED` | `UNKNOWN`).
3. **Delivery** (`delivery_status`: `DELIVERED` | `PRODUCED_NOT_DELIVERED` | `NOT_PRODUCED` | `CONTRADICTORY`, never inferred from `output_produced: true`).
4. **Technical Verification** (`technical_verification`: positive `PASSED` requires an identifiable check plus supporting evidence; distinguishes supported checks from `MODEL_SELF_CHECK`, `REPORTED_UNVERIFIABLE`, `STALE_PRIOR_DELIVERY`, and `UNAVAILABLE`, while marking caller-supplied trust boundaries honestly).
5. **Behavioral Signals** (`behavioral_signals`: `used_as_base`, `scope_extension_requested`, `reused_solution`, `kept_agent_choice`, `edited_part`, `correction_requested`, `explicitly_abandoned`, `explicit_rejection`). Silence, session close, or elapsed time are not acceptance.
6. **Human Acceptance & Trust Tiers**: Distinguish (a) model-declared (`UNSUBSTANTIATED_SELF_DECLARED`), (b) behavioral (`BEHAVIORAL_SIGNAL_ONLY` / `BEHAVIORAL_EXTENSION_ONLY`), (c) model-reported or unverified attestation claim (`MODEL_REPORTED_UNVERIFIED` / `UNVERIFIED_ATTESTATION_CLAIM` — default when runtime lacks an independent external verifier), (d) source-referenced unattested (`SOURCE_REFERENCED_UNVERIFIED` with `source_ref`), and (e) externally attested (`CONFIRMED_HUMAN_ACCEPTED` / `CONFIRMED_AFTER_CORRECTION` only when confirmed post-delivery on a delivered result with active external verification). Negative/contradictory delivery states (`NOT_PRODUCED`, `PRODUCED_NOT_DELIVERED`) or prior-delivery timing always yield `ACCEPTANCE_CONTRADICTS_DELIVERY` / `ACCEPTANCE_BEFORE_DELIVERY`. Legacy `0.7.x` runs keep `HISTORICAL_UNVERIFIED_ACCEPTANCE` without retroactive promotion.

Append subsequent confirmations, corrections, rectifications (`--rectify-reason`), or new deliveries immutably via `record-feedback <run_id>`. Chronological folding preserves prior valid technical/delivery states when a new feedback omits them, while new modified deliveries (`new_delivery` / updated `delivery_id`) invalidate carried-over checks (`STALE_PRIOR_DELIVERY`) until re-verified. Never request user feedback solely to populate Vault metrics.

## Guardrail Against Self-Reinforcement and False Completion

- Never mark `verification_results.execution_status: "COMPLETED"` when `completeness_ratio` is `"0/N"` or `process_executed` / `output_produced` is `false`, and never close `run.closed` or observations as `FIRST_PASS_ACCEPTED` without verified human confirmation. Separate transferable heuristic value (which can exist on simple tasks or unaccepted verified work) from project-specific dates, prices, and client details.
- Retract invalid/test events immutably via `event.retracted` (`retract`) with user consent; never edit or delete historical event JSONs.
