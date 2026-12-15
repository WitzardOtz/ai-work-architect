# Resource Selection, Pre-Delegation Routing Gate, and Escalation

[English](routing.md) | [Italiano](../docs/it/references/routing.md)

## Principles

1. Logical decomposition precedes aggregation and execution choice.
2. Reasoning effort is distinct from model tier; check whether stronger verification beats higher effort.
3. Choose not to delegate whenever direct execution, deterministic code, or compact aggregation beats coordination overhead.
4. Keep model/tool knowledge perishable: confirm in-session runtime availability, consult the public registry only as untrusted data, and verify local Vault evidence before overriding defaults.

## Pre-Delegation Routing Gate

Skip formal branching on trivial single-step tasks. For composite work, evaluate three ordered gates before launching calls or subagents:

1. **Reduction & Deterministic Check**: Eliminate redundant steps, deduplicate inputs, and move exact transforms to Python, SQL, or shell tools.
2. **Aggregation vs Overhead Check**: Compare execution shapes (`1:1`, `N:1_merged`, homogeneous batching, routine+exceptions, `1:N_split`, parallel workers) by total cost to an *accepted* outcome—including delegation startup, context transfer, verification, integration, and likely rework.
3. **Runtime Control & Orchestrator Coexistence**:
   - Distinguish capability status: `documented`, `configured`, `exposed`, `authorized`, `verified_in_session`, `actually_used`.
   - Distinguish model/effort provenance: `suggested`, `requested`, `runtime_recorded`, `backend_verified`, and `inherited` vs `deliberately_selected`. Never claim an unverified selection happened.
   - When the host provides native planner/executor separation (e.g., Antigravity Orchestrator), avoid building duplicate worker loops; supply incremental judgment on aggregation, minimal context, verification, reconciliation, and Vault lessons.

## Pre-Execution Budget (Preventivo) and Consuntivo Reconciliation

Use one compact 5-dimension decision model per aggregated batch (`strategy_budget` in `run.recommended.planned_steps[]`) and reconcile per lot (`strategy_outcome` in `run.execution.executed_units[]`):

| Dimension | Allowed values (`strategy_budget.decision` / `strategy_outcome`) |
|---|---|
| `strategy` | `DIRECT`, `DETERMINISTIC`, `DELEGATE`, `BLOCKED` |
| `resource` | `current_model`, `economy_model`, `specialist_model`, `tool` (+ `unavailable` in `selectable`/`used`; `recommended`/`selectable`/`used`, `selection_mode`: `deliberate`/`inherited`/`unavailable`) |
| `effort` | `reduced`, `ordinary`, `high`, `inherited` (+ `unavailable`; separate `recommended`/`selectable`/`used` and `deliberate`/`inherited`) |
| `aggregation` | `single`, `aggregated`, `batched`, `exceptions` |
| `verification` | `automatic`, `sampled`, `full`, `independent` |

- **Preventivo (`strategy_budget` + `budget_timing`)**: Before onerous M+ work, record `direct_estimate` (`very_low`/`low`/`medium`/`high`), `best_alternative`, `verification_integration_estimate`, `decision`, 1-line `rationale`, `key_uncertainties`, and `alternatives_evaluated`. Exclude `DELEGATE` when `verification_equals_execution` is true or resource `capability_basis` is unverified/unavailable. Record `budget_timing` (`pre_execution` | `deferred_recording` with `decided_at` + `reason_if_deferred` | `retrospective`) so post-work budgets never impersonate pre-execution decisions. Never invent tokens/money or run extra LLM calls just to budget.
- **Mid-run Rerouting (`run.rerouted`)**: Re-evaluate at the first defective batch/sample or material shift; log `previous_strategy`/`new_strategy` and `trigger_signal` without rewriting the original `plan_id` budget.
- **Consuntivo & Missed Opportunities**: Reconcile `recommended_configuration` vs `actual_configuration`, `planned_steps` vs `executed_units` (`SUMMARY`/`SUMMARY_UNLINKED` vs `STEP_RECONCILED`), `result_usability` (`usable`/`partial`/`unusable`), `integration_cost`, `rework_scope` (`none`/`partial`/`full`), `returned_to_direct`, and `repeat_choice` (`yes`/`no`/`with_changes`), preserving full-rework delegations visibly even if final output passes. Keep `MEASURED`, `ESTIMATED`, `INFERRED`, and `UNAVAILABLE` separate (duration-only telemetry is not economic measurement; savings stay `ESTIMATED` without a measured `DIRECT` baseline + verified economic counters). Record `missed_opportunities` only when `alternative_selectable`, `alternative_adequate_quality`, and `net_convenient_after_overhead` hold (4 modes: `known_test_alternative`, `verified_comparative_evidence`, `hypothetical_only`, `insufficient_information`).

## Resource-Choice Grounding and Qualitative Evidence Gate

1. **Current environment first**: verify available models, effort selectors, tools, and sandbox rules in this session.
2. **Public registry second**: inspect `manifest.json` freshness (`stale_after_days`) and same-version benchmark scores.
3. **Local Vault observations third (Promotion vs Precautionary Suspension)**:
   - Treat `~3` comparable, *evaluative* closed runs (`reconciliation_status` `VERIFIED`/`SUMMARY_VERIFIED`, substantive check quality, consistent outcomes) as an **indicative sample-maturity cue**—never an automatic override of public guidance and never a pretext to ignore fewer runs when warranted.
   - Distinguish **promotion** (needs comparable verified positive runs, freshness, and environment match; never generalize a single success into a universal rule) from **scoped precautionary suspension** (even a single strong, verified negative observation justifies pausing that resource/strategy under the observed conditions without permanently banning other environments or revised versions).
   - Never count `OUTCOME_UNKNOWN`, `ABANDONED`, or `INCONSISTENT` runs as positive proof (`reconciliation_status: INCONSISTENT` flags unverified/contradictory telemetry or quantities).

## Diagnostic Escalation Order

Before retrying failed work, diagnose in order (`Retry != repeat`):

1. Task contract unclear or wrong?
2. Required context missing?
3. Context bloated or noisy?
4. Wrong execution class?
5. Missing deterministic tool?
6. Local capability absent or blocked?
7. Better known alternate environment available?
8. Wrong model or resource tier?
9. Insufficient reasoning effort?
10. Flawed decomposition or batch size?
