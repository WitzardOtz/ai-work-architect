# Changelog

[English](CHANGELOG.md) | [Italiano](docs/it/CHANGELOG.md)

## 0.8.0-rc4 — 2026-12-15 (pre-release; Release Candidate RC4 — Block B Final Closure)

Published as a GitHub pre-release. Functionally identical to the frozen candidate `0.8.0-rc4-block-b-final` (skill package SHA-256 `fc716e87…475740`); only the version string changes from `0.8.0` to `0.8.0-rc4`, so clients see an update now and again at the final 0.8.0.

Final hardening fixes on top of Block B.1 (`CACHE_VERSION = "0.16"`, `schema_version: "1.0"` unchanged, `SKILL.md` / `docs/it/SKILL_IT.md` unchanged at `+0 B`):

- **Unified Strategy Coverage Rule (`_summarize_units_strategy_coverage`, `_aggregate_dimension_status`, `_compute_strategy_reconciliation`)**: Inspects all pertinent executed units before filtering `strategy_outcome` and enforces the uniform aggregate rule from execution to lot to run (`VERIFIED` only when every pertinent unit is documented coherently; any missing unit yields `PARTIAL`, keeping quantitative completeness separated from strategy coverage).
- **Partial-Coverage & Sequence Accounting**: Prevents promoting an earlier known unit to `final_strategy` when the last pertinent unit lacks `strategy_outcome`, separates `MIXED_COMPLETE` from `INCOMPLETE` sequences, preserves documented delegation attempts (`ATTEMPTED_TRACE_INCOMPLETE`) while blocking `PLANNED_NOT_ATTEMPTED` claims on incomplete traces, avoids double-counting `N:1_merged`/`REPLACED`/`REWORK` units, keeps `INCONSISTENT` contradictions visible even alongside missing data, and bumps `CACHE_VERSION` to `"0.16"` for automatic cache rebuild across SQLite, `ReadOnlyVaultReader`, CLI, and compacted indexes.

### 0.8.0 — 2026-12-14 (Release Candidate RC4 — Block B.1: Evidence Integrity & Experimental Validity)

Hardening fixes on top of Block B (`CACHE_VERSION = "0.15"`, `schema_version: "1.0"` unchanged, `SKILL.md` / `docs/it/SKILL_IT.md` unchanged at `+0 B`):

- **B1-A / B1-B — Executed Strategy Accounting & Rework vs Return-to-Direct (`_compute_strategy_reconciliation`)**: Never uses `planned_strategy` as fallback for `final_strategy` (`final_strategy=None` / `actual_strategy_status="UNKNOWN"` when `strategy_outcome` is missing, flagging `missing_strategy_outcome_for_executed_lot` and `strategy_verification_status="PARTIAL"` while keeping quantitative completeness distinct); separates `planned_strategy_counts`, `executed_strategy_counts`, and `final_strategy_counts` across `DIRECT`/`DETERMINISTIC`/`DELEGATE`/`BLOCKED` so planned-only or abandoned delegations yield `delegated_lots_count=0`; distinguishes `FULL_REWORK`, `COMPLETED_PARTIAL_REWORK`, `SWITCHED_FOR_REMAINING`, and flags incompatible rework/return signals (`INCONSISTENT`) instead of silently escalating partial rework or direct-only runs to full rework.
- **B1-C — Joint Temporal & Completeness Verification of Budgets (`_validate_budget_timing`, `_compute_strategy_reconciliation`)**: Validates `occurred_at`, `decided_at`, `recorded_at`, and `first_exec_occurred_at` jointly (rejecting `decided_at`/`recorded_at` after `occurred_at` and marking `pre_execution` claims after execution as `INCONSISTENT` with `probative_pre_execution=false`), tracks `budget_completeness` (`COMPLETE`/`PARTIAL`/`MISSING`), and grants `probative_pre_execution=true` only with complete comparative budgets and verifiable pre-execution timestamps.
- **B1-D — Relational Validation & Deduplication of Missed Opportunities**: Verifies `step_id` existence and `chosen_strategy` coherence against the reconciled lot, deduplicates identical entries without suppressing distinct alternatives/reroutes on the same lot, and isolates unresolved/inconsistent/duplicate references from counted missed opportunities.
- **B1-E — Verifiable Measured Savings (`_validate_economic_comparison`, `_compute_strategy_reconciliation`)**: Preserves `declared_savings_claim_status` while keeping boolean-only `has_direct_measured_baseline=true` as `DECLARED_UNVERIFIED` unless all comparative terms (`baseline_value`, `observed_value`, non-duration `metric_unit`, `data_source`, `comparison_scope`, `comparable_conditions`, `quality_equivalent_verified`, `overhead_included`) are verified and consistent with telemetry; keeps duration, tokens, verified money, human time, quota, and integration cost separated.

### 0.8.0 — 2026-12-14 (Release Candidate RC4 — Block B: Autonomous Execution Strategy Decision)

Implemented on top of Block A technical closure (`CACHE_VERSION = "0.14"`, `schema_version: "1.0"` unchanged, no new event types, R1/R2/R8 invariants preserved):

- **B1–B5 Comparative Budget & 5-Dimension Strategy Model (`_validate_strategy_budget`, `_validate_budget_timing`, `_validate_resource_or_effort_spec`)**: Validates optional per-batch `strategy_budget` (5 dimensions: `strategy` `DIRECT`/`DETERMINISTIC`/`DELEGATE`/`BLOCKED`, `resource`, `effort`, `aggregation`, `verification`; 3-state `recommended`/`selectable`/`used` + `deliberate`/`inherited`), excludes `DELEGATE` when `verification_equals_execution` or unverified/unavailable capability, validates `budget_timing` (`pre_execution`/`deferred_recording`/`retrospective`), and enforces `DIRECT_MOTIVATED` vs `DIRECT_ALTERNATIVES_NOT_EVALUATED`.
- **B6, B9, B10 Reconciliation, Telemetry Qualification, Re-evaluation & Missed Opportunities (`_compute_strategy_reconciliation`, `_check_telemetry_coherence`, `_validate_strategy_outcome`, `_validate_missed_opportunities`)**: Reconciles `planned_steps` vs `executed_units` per lot with `result_usability`, `integration_cost`, `rework_scope`, `returned_to_direct`, `repeat_choice` (`yes`/`no`/`with_changes`), and explicit `full_rework_delegation` detection even on passing final output; rejects positive `monetary_cost` without `tariff_verified=true` and classifies duration-only `MEASURED` telemetry as `PARTIAL` (`duration_only_not_economic_measurement`); preserves original `first_recommended` across `run.rerouted` and flags same-`plan_id` retroactive rewrites; validates the 4 missed-opportunity evidence modes (`known_test_alternative`, `verified_comparative_evidence`, `hypothetical_only`, `insufficient_information`).
- **B7–B8 Portability & Superseded Lesson Exclusion (`_is_lesson_superseded`, `_group_environment_lessons`, `awa_cli.py --include-superseded`)**: Excludes `SUPERSEDED`/`OBSOLETE`/`STALE`/`REVOKED` lessons from active `environment_lessons` (surfaced in `excluded_superseded_lessons`) and flags active `prior_lessons_consulted` citations of retracted/superseded events across SQLite, `ReadOnlyVaultReader`, `compact()`, and `rebuild_cache()`.

### 0.8.0 — 2026-12-14 (Release Candidate RC4 — Block A Technical Closure)

Implemented in the Block A technical closure on top of Block A.2 (`CACHE_VERSION = "0.13"`, `schema_version: "1.0"`, `SKILL.md` / `SKILL_IT.md` / `references/*.md` unchanged, R3–R7 still deferred):

- **Intervention A — Composite & Intra-Item Technical Evidence Integrity (`_inspect_technical_evidence`, `_evaluate_technical_verification`, `CACHE_VERSION = "0.13"`)**: Inspects all recognized fields within each item of `results` without short-circuiting so intra-item contradictions (e.g., `passed=true` paired with `status="FAILED"` or `failed_checks=1`) classify as `CONTRADICTORY_EVIDENCE_FAILED` (`verified=false`); explicit `PARTIAL` entries combined with positive items classify the full check as `PARTIAL` (`verified=false`) rather than promoting `exit_code=0`; results containing solely `NOT_TESTED`/`NOT_PERFORMED`/`UNKNOWN` classify as `NOT_PERFORMED` (`verified=false`) instead of `PASSED`; exit-code-only checks and harmless extra metadata remain compatible; negative, partial, contradictory, and unexecuted qualifications propagate consistently across SQLite, `ReadOnlyVaultReader`, `compact()`, `rebuild_cache()`, `evaluative_run_counts`, and `environment_lessons` (`fast_path_eligible=false`, `requires_current_verification=true`, auto-rebuilding older `0.12` caches).
- **Intervention B — Isolation Preservation Across `init-local` and `init-shared` (`_inspect_existing_config_isolation`, `AWAConfig.load`, `AWAConfig.save`, `awa_cli.py`)**: Before resolving Vault or cache destinations or writing directories, inspects the selected configuration file (via `--config`, `AWA_CONFIG_PATH`, or default path), resolves relative `isolated_root` against `config_path.parent`, refuses external targets, perimeter-widening overrides, and malformed/unreadable existing config files with `IsolationViolationError` (byte-identical preservation, zero writes/opens on external targets or HOME), while preserving `isolated_root` on legitimate internal re-initializations and keeping ordinary non-isolated configs, external shared Vaults, and fresh first-time initializations unchanged.

### 0.8.0 — 2026-12-14 (Release Candidate RC4 — Block A.2: Stabilization of R1 & R2)

Implemented in Block A.2 on top of Block A.1 (`CACHE_VERSION = "0.12"`, `schema_version: "1.0"`, R3–R7 still deferred):

- **Anomaly A — Trust-Boundary-Honest & Evidence-Verified Technical Verification (`_inspect_technical_evidence`, `_evaluate_technical_verification`, `verification_verifier`)**: `externally_verified=true` supplied by the caller alone no longer grants `independent=true` or `verification_trust_boundary="externally_attested"` (preserved only as `claimed_externally_verified` unless an external `verification_verifier` callback confirms it); corroborated deterministic checks still retain `PASSED` / `verified=true` / `evidence_supported=true`. Boolean `exit_code` values (`True`/`False`) are rejected as `invalid_boolean_exit_code` rather than matching `0`, non-zero integer `exit_code` and explicit negative `results` override claimed `PASSED` (`FAILED`, or `PARTIAL` with visible `failed_count` when mixed), uninterpretable `results` remain `REPORTED_UNVERIFIABLE`, and contradictory/mixed checks never promote `verified_positive_outcomes` or `fast_path_eligible`.
- **Anomaly B — Separate `artifact_version` & `delivery_id` Tracking (`_fold_run_r1_dimensions`)**: Changes to `artifact_version` with the same `delivery_id`, changes to `delivery_id`, `new_delivery=true`, or post-correction deliveries bump `delivery_version`, reset `execution_status`, `output_status`, and `delivery_status` to `UNKNOWN` (`NOT_PRODUCED` if `output_produced=false`), invalidate carried-over checks as `STALE_PRIOR_DELIVERY`, keep prior acceptances isolated in `prior_version_acceptances`, track `version_history`, and fold late feedback referencing an earlier `(delivery_id, artifact_version)` without bumping or mutating the newer version.
- **Anomaly C — Per-Version Chronological Acceptance Preservation (`_eval_single_acceptance_event`, `_evaluate_acceptance_state`)**: Confirmed human acceptance (`CONFIRMED_HUMAN_ACCEPTED` / `CONFIRMED_AFTER_CORRECTION`) is preserved—together with `accepted_by_event_id`, `accepted_at`, `provenance`, `attested_by`, and `confirmed_first_pass`—across subsequent neutral/behavioral feedback (`used_as_base`, `reused_solution`, `kept_agent_choice`, `scope_extension=true`, notes), superseded by explicit rejection/correction or delivery-version change, cleanly cleaned by `retract()`, and kept identical across SQLite, `ReadOnlyVaultReader`, `compact`, and `rebuild_cache`.
- **Anomaly D — Config-Defined `isolated_root` Enforced on `--read-only --vault` (`awa_cli.py`, `resolve_isolated_root`)**: When `--config` (or an existing `AWA_CONFIG_PATH`) is used alongside `--read-only --vault`, configuration and `isolated_root` are loaded and enforced before opening any external Vault or index path (without falling back to global config or reading external paths under `sys.addaudithook`), while ordinary `--config` shared-cloud configs remain compatible, pure `--read-only --vault` without config stays zero-touch, and nested compatible `isolated_root` perimeters preserve the narrower restriction while rejecting disjoint perimeters.

### 0.8.0 — 2026-12-14 (Release Candidate RC4 — Block A.1: Hardening R1 & R2)

Implemented in Block A.1 on top of Block A (`CACHE_VERSION = "0.11"`, `schema_version: "1.0"`, R3–R7 still deferred):

- **Anomaly A — Trust-Boundary-Honest Human Acceptance (`_evaluate_acceptance_state`, `acceptance_verifier`)**: Caller-declared `runtime_attested` / `dedicated_human_mechanism` or positive booleans alone no longer grant `CONFIRMED_HUMAN_ACCEPTED`; without an independent external `acceptance_verifier` and valid delivery/timing/target preconditions (`DELIVERED`, `confirmed_after_delivery=True`, `pertinent_to_result=True`, non-empty `attested_by`, matching run/delivery ID, `actor_type != "model"`), claims stay `UNVERIFIED_ATTESTATION_CLAIM`, `MODEL_REPORTED_UNVERIFIED`, `SOURCE_REFERENCED_UNVERIFIED`, `ACCEPTANCE_CONTRADICTS_DELIVERY`, `ACCEPTANCE_BEFORE_DELIVERY`, or `ACCEPTANCE_TARGET_MISMATCH` across runs, `pattern.observed`, `skill.observed`, `capability.observed`, counters, and Fast-Path.
- **Anomaly B — Non-Inferring Separation of Execution, Output Production, Delivery & Verification (`_evaluate_technical_verification`)**: Never infers `COMPLETED` from tool presence/executed units, `DELIVERED` from `output_produced: true`, or `PASSED` from completion alone; requires identifiable check + supporting evidence (`REPORTED_UNVERIFIABLE` otherwise) and separates `reconciliation_verified_outcomes` from qualitative verification.
- **Anomaly C — Chronological Multi-Event R1 State Folding (`_fold_run_r1_dimensions`)**: Subsequent `record-feedback` calls preserve prior valid execution, output, delivery, and technical verification states across SQLite, `compact`, `rebuild-cache`, and `ReadOnlyVaultReader`, invalidate carried-over checks on new modified deliveries (`STALE_PRIOR_DELIVERY`), support explicit rectifications (`--rectify-reason`), and supersede stale positive feedback after subsequent negative feedback.
- **Anomaly D — Centralized `--read-only` CLI Gate & Alternative Config vs Isolation Distinction**: `READ_ONLY_ALLOWED_COMMANDS` rejects `init-local`, `init-shared`, and all mutating commands before any path/disk/SQLite call regardless of option order; `_merge_cli_flags` blocks option-order weakening/widening; `config_selection_mode` and documentation clearly distinguish alternative configs (`AWA_CONFIG_PATH`) from binding isolation (`AWA_ISOLATED_ROOT` / `--isolated-root`), with a 2-step isolated setup & verification procedure.

### 0.8.0 — 2026-12-14 (Release Candidate RC4 — Block A: R1, R2, R8)

Implemented in Block A (R3–R7 deferred to subsequent blocks):

- **R1 — Separate Execution, Delivery, Technical Verification, Behavioral Signals & Human Acceptance (`CACHE_VERSION = "0.10"`, `schema_version: "1.0"`)**: `_evaluate_acceptance_state` and `_extract_execution_delivery_verification` separate the 5 dimensions across `run.execution`, `run.closed`, `pattern.observed`, and `skill.observed`; self-declared or `model_reported` `FIRST_PASS_ACCEPTED` never increments `confirmed_human_accepted_outcomes`, `verified_positive_outcomes`, `indicative_sample_maturity`, or `fast_path_eligible`; prior corrections disqualify `FIRST_PASS_ACCEPTED` on original delivery; `record_feedback` (`record-feedback`) appends immutable post-closure feedback preserving `initial_outcome` and `outcome_history[]`; legacy `0.7.1` events keep `HISTORICAL_UNVERIFIED_ACCEPTANCE` without retroactive verification.
- **R2 — Deterministic Path Resolution & Strict Isolation (`--isolated-root`, `AWA_ISOLATED_ROOT`, `AWA_CONFIG_PATH`)**: Enforces perimeter containment across config, Vault, events, indexes, SQLite `cache_db` (including `-wal`/`-shm`), and `AWAConfig.child_env()`; anchors non-global null/omitted `cache_db` under `<isolated_root>/.awa-cache/` or `<config_dir>/.awa-cache/` (fixing `init-local` `cache_db: null` leakage into `~/.ai-work-architect/cache/`); anchors relative config paths to `config_path.parent`; makes `--read-only`, `--vault`, and common flags order-independent across subcommands via `parents`; adds `--allow-degraded` diagnostics without silent global fallback.
- **R8 — Proportionality, Portability & Lightweight Context**: Keeps `SKILL.md` compact while clarifying fast-path direct execution regardless of prompt brevity, independence of task complexity vs reusable lesson value, clean user output hiding internal jargon, and capability-driven degradation without shell/CLI/Vault/subagents/telemetry.

### 0.8.0 — 2026-12-13 (Release Candidate RC3)

Implemented (deterministic runtime & tests + updated methodology/docs):

- **Operational Budget ↔ Actual reconciliation & quantitative integrity (`CACHE_VERSION = "0.9"`, `schema_version: "1.0"`)**: `_check_quantitative_coherence` enforces real delivered/reused coverage against claimed completion ratios (no bypass via `deduplication_applied` or `reused_results_count: 0`, distinguishes multi-stage sequential pipelines and `REWORK` vs delivered outputs, and returns `PARTIAL` when deduplicated output lacks explicit delivery metrics); `_project_run_reconciliation` assigns `HISTORICAL_UNVERIFIED` when historical runs lack reconciliation/verification evidence while preserving `SUMMARY_VERIFIED` for verified lightweight `DIRECT TASK` runs and tracking `telemetry_verified_positive_outcomes` separately from execution verification in `_compute_evaluative_run_counts`.
- **Read-only completeness, retraction validation & anomaly diagnostics (`ReadOnlyVaultReader`)**: reuses canonical `_validate_payload` on known event types (catching missing `target_event_id`, non-ULID targets, and self-retractions as `invalid_retraction` anomalies with `completeness: "PARTIAL_INVALID_EVENTS"` and `retractions_verifiable: false`), preserves valid retractions arriving before their targets and unknown future `event_type`s, and keeps zero-write / zero-SQLite guarantees even under error conditions.
- **Qualitative evidence gate & Fast-Path safeguards**: aligns references so `~3` comparable verified runs indicate sample maturity without automatic overrides, and separates promotion from scoped precautionary suspension (`doctor` and `fingerprint` remain deferred to `0.8.1`).

Deterministic suites passed locally (synthetic isolated fixtures):

- `python tests/smoke_test.py`, `python tests/l4a_test.py` (including recurring strategy Fast-Path), `python tests/reconciliation_test.py` (positive `N:1_merged`, `SUMMARY_UNLINKED`, mixed 1:N/rework, negative rejections, and `0.7.1` compatibility), `python tests/regression_test.py`, and `python tests/package_check.py`.

Not yet verified in this RC:

- Behavioral trials P1–P4 (spontaneous activation, real sub-delegation cost/quality), live OpenAI Dots connector validation, and historical 111-event Vault replay (no isolated snapshot pre-staged).

## 0.7.1 — 2026-12-10

Implemented:

- Knowledge reuse across environments: `query-context` now returns `pattern_observations` and `skill_observations` (previously recorded but never read back), and completes capability observations with `configuration`, `metrics`, `notes`, `applies_when`, the parsed note fields (`lesson`), `source_event_id` and `recorded_by`; runs add `failure_mode` and `notes`. Filters by task family and by the environment an observation applies to (`--environment-key`, `--current-environment-only`). `compact` writes `index/patterns.json`, adds notes to `capability-view.json` and `recent-runs.json`, and lists its indexes in the manifest. Added fields only: existing fields, events and readers are unchanged; no new event type, no schema change.
- `observe-pattern` and `observe-skill` take `--environment-key` (the environment the observation is about; the event header still names who recorded it), and all observation commands take `--applies-when`.
- Skill and logging reference: an explicit check for reusable lessons before closing a run, the note convention `applies_when / scope / observed / solution / avoid / evidence`, session versus environment versus device scope, and a "Lessons to record" list in the report when writing is not allowed. Cloud adapters: how to read lessons from the index, apply retractions, add newer lessons and fall back to the canonical events.
- CLI: `--environment-id` and `--device-id` before the command, or the variables `AWA_ENVIRONMENT_ID` and `AWA_DEVICE_ID`, set the identity used by a call (option, then variable, then configuration file). Every command that writes or filters events uses it; the configuration file is never changed, empty values are refused, and `status` reports the identity in use and its source. Several agents on one device can share one configuration and Vault without recording events under another agent's name. Existing configurations and events need no change.
- `status` adds `host_hint`: a suggested `environment_id` from recognized host variables (currently Antigravity IDE's and CLI's), never applied automatically, and an `identity_note` when it differs from the identity in use.
- Capabilities: the reference now separates installed, offered, accessible and authorization-only capabilities using the existing statuses and an optional `evidence` field; `probe` reports a tool as `AVAILABLE` only if it ran, not because it is installed. The skill states the same rule.
- Skill: check `status` before recording events and use `--environment-id` when the configuration belongs to another agent.
- Antigravity: Desktop, IDE and CLI described separately; Windows check that tells a missing `agy` from one missing from the PATH; native plugin installation in Antigravity Desktop and IDE, safe migration from a skill installation (links, junctions, backup, rollback), manual update procedure and a request to delegate the installation to the Antigravity agent. Environment profile updated with capabilities tested and capabilities only reported.
- Antigravity manifest: adds `author`, `homepage`, `repository` and `license`; `$schema` is kept, since Google's published schema lists it. The manifest validates against that schema.
- Claude Code marketplace: adds a description (`claude plugin validate` no longer warns).
- Package check: verifies the Antigravity manifest's keys, name, logo and author URL.
- Skill description shortened to 498 characters: ChatGPT rejects descriptions longer than 500. The package check now enforces 500 instead of 1024.

Tested:

- L4a on an isolated Vault (`tests/l4a_test.py`, also run by the regression test): five lessons (restriction, failure, solution, alternative, applicability condition), one recorded by another environment than the one it applies to, retrieved by a second identity through `query-context`, `index/patterns.json` and a simulated reader without CLI (index, newer lessons, canonical fallback); one retraction removed from every path; identical results after `rebuild-cache`. Reading by a real connector-only client (Dot) is not tested.
- New regression test: two environments on one device and one Vault; every event-writing command, option over variable over configuration, configuration unchanged, refused empty overrides, older configuration files.
- Antigravity Desktop 0.7.0 on Windows 11 (9 December 2026, reported by the Antigravity agent and confirmed by screenshots): plugin loaded from the global plugins folder with version, logo and command; migration from a linked skill folder without deleting the target; the CLI read an existing shared Vault and wrote one valid environment profile.
- Antigravity IDE 0.7.0 on Windows 11 (9 December 2026): same global plugin and `SKILL.md` as Desktop; AWA CLI working and shared Vault readable (no event written); `agy` 1.5.27 present in Antigravity's folder but not on the PATH.
- Antigravity CLI 1.5.27 on Windows 11, run with its full path: `agy plugin list --json` showed AWA enabled, 0.7.0, from the same global folder; `/ai-work-architect:ai-work-architect` invoked AWA in an interactive session, with healthy shared persistence (Vault outside the workspace reached through a sandbox exception authorized by the user). One installation serves Desktop, IDE and CLI.
- Antigravity CLI, Vault round trip (9 December 2026): with a sandbox exception authorized by the user, a valid CLI environment profile was published, `compact` ran and `env-list` showed it; configuration and repository unchanged. Sandbox limits observed in standard mode: no filesystem outside the workspace, no personal configuration or Vault, no shell network.
- Host hint for Antigravity CLI and probe rule: unit tests (CLI variables, path values never repeated, variables shared by IDE and CLI ignored, installed-but-blocked tools not available).
- Host hint: unit tests with Antigravity IDE variables, no variables, a variable shared by several hosts and conflicting variables.

Not yet verified:

- Antigravity CLI: installing AWA from scratch (`agy plugin install`, `validate`) and updating from a remote source; installation from GitHub and updates other than copying the folder; other operating systems; stability of the Antigravity IDE and CLI host variables.
- Claude Code installation and updates; Codex update from 0.6.2 through the marketplace.

## 0.7.0 — 2026-12-09

- Add Antigravity manifest and local validation/installation procedure; native testing pending.

- Add a generated Claude Code marketplace and plugin manifest; native installation tests pending.

- Codex can install the plugin straight from this GitHub repository: the repository now contains a Codex marketplace (`.agents/plugins/marketplace.json`) and the plugin folder `plugins/ai-work-architect/`, generated by `python scripts/build_release.py --sync-plugin`. The package check fails when the folder is out of date. Installation from GitHub was verified in the Codex desktop app on Windows; README and practical guides now recommend it. No change to the skill's behavior.

## 0.6.2 — 2026-12-03

- Add the `event.retracted` event and the CLI commands `retract` and `retracted`. A retraction takes a test or mistaken event out of every view (run state, environment profiles, observations, indexes) without editing or deleting its file. It is stored in the Vault, so every environment applies it, and gives the same result whatever the order in which files arrive. Retracting `run.started` removes the run; retracting `run.closed` reopens it.
- Add `schemas/event.schema.json`, the public schema of a Vault event, and the CLI command `validate-event`, which checks event files against it, including the file name and month folder, and reports size and SHA-256. It needs no configuration, so cloud agents that write events through a Drive connector can use it.
- The CLI now checks every event against the schema before writing it; invalid events leave no file.
- Cloud adapter guidance: validate before uploading, read back and compare the hash, avoid duplicate writes after an unclear upload, create month folders only when authorized, and list folders directly when search returns nothing.
- Add an environment profile for OpenAI dots, based on one interoperability test.
- Codex plugin package: the manifest now includes the long description, capabilities, brand color, suggested prompts and icon (`assets/icon.svg`) that Codex requires; the package check verifies them.
- The event cache is rebuilt automatically on first use (cache version 0.6). Event files and schema version 1.0 are unchanged. Versions before 0.6.2 read Vaults that contain retractions without errors but still show the retracted events.

## 0.6.1 — 2026-11-19

- Add `scripts/build_release.py`, which builds two installable packages for each release: `ai-work-architect-skill.zip` (skill folder for Claude, Claude Code, Antigravity and other agents) and `ai-work-architect-codex-plugin.zip` (Codex plugin layout with `.codex-plugin/plugin.json`, so Codex shows the right version). Only package files are included.
- README and practical guides: install table per environment, with links to the latest release packages; GitHub's automatic source archives are no longer the recommended way to install.
- The package check now builds both packages and verifies their layout and manifest version.
- No change to the skill's behavior, the CLI, configuration, events or cache.

## 0.6.0 — 2026-11-17

- Read the public [AWA resource registry](https://github.com/WitzardOtz/awa-resource-registry) before naming a model: facts, benchmark results and vendor guidance, each dated and sourced. Order of evidence: current environment, registry, Vault, host knowledge.
- Vault evidence prevails over public benchmarks for a task family after at least three closed runs with the same resource; registry model IDs are used as Vault resource IDs.
- Add guidance from the Claude Fable 5.2 prompting guide that applies to any model: effort settings do not carry over between models; lower effort instead of asking the model to think less; subagent cost; ownership and change scope in the task contract; a settled decision does not stop reporting an earlier error; phrase organization rules as approval steps rather than absolute bans; prune outdated cautions from project notes.
- No change to the CLI, configuration, events or cache.

## 0.5.0 — 2026-11-12

- Release the instruction changes previously listed as unreleased (below) and bump the runtime version so installed copies can be told apart. Config, event and cache schemas are unchanged.
- Fix run state depending on the order in which event files were ingested. A cache rebuild or an out-of-order sync could leave closed runs pending and drop their recommendation/execution data; the smoke test failed intermittently for this reason. Run state is now derived from all events of the run, the most recently verified environment profile wins, and caches built by the older logic are rebuilt automatically. Event files and schemas are unchanged.
- Add an explicit rule that model/tool knowledge is perishable: verify the current environment's offer before naming a resource, and mark unverified names as such.
- Document the observation commands (`observe-capability`, `observe-skill`, `observe-pattern`, `query-context`); run events alone do not build resource knowledge.
- Rename the Italian skill translation to `docs/it/SKILL_IT.md`: a package with two files named `SKILL.md` is rejected by upload-based hosts, so the complete folder could not be installed there.
- Reference the bundled CLI and every supporting file from `SKILL.md`, and define the behavior of a `SKILL.md`-only installation.
- Review the Claude, Codex and Antigravity environment profiles (cloud Cowork sessions, remote agents, multi-agent features) and add review dates.
- Mark `project.updated` and `artifact.registered` as reserved event names not written by the current CLI.
- CLI: add `--version`; report a missing configuration, an invalid outcome or invalid JSON as a one-line error with exit code 2.
- Add `tests/package_check.py` and a CI workflow; tests print the version from the code. State the Python requirement (3.9+).

- Provide paired English/Italian README, practical guides, skill instructions, operational references, environment notes and templates with language links and a coverage index. Preserve machine identifiers and the official English Apache legal text, with separate Italian and English explanations.

- Give the first company configurator a copyable colleague onboarding message using a verified shared profile reference; later users reuse company context while checking their own scope and access. Local-only references produce an explicit draft, not a false sharing claim.

- Add optional organization-context wizard: connect selected sources or build private profiles, separate constraints/preferences, review and activate per project/workspace, and support updates/disconnection without resetting persistence.
- Add organization profile, source-index and binding templates; integrate scoped constraints into setup, resource routing and project checkpoints. No organization is configured by installation; private content is excluded from the public package and global learning.

- License the distributed AWA package under Apache-2.0; add the full license and package metadata. Private user materials are outside this license grant.

- Fix Windows replacement of mutable configuration and derived Vault indexes; preserve event-write behavior. Add regression coverage for repeated compaction, configuration save and unchanged historical events.

- Add conversational first-run setup: inspect existing profiles, guide local/shared storage choice, verify adapter round trips, and distinguish local access from cross-device sync. Drive remains optional; preserve existing configuration on failures.

- Add optional controlled improvement: bounded baseline/candidate comparisons, separate validation cases, explicit ADOPT/REVISE/REJECT/KEEP_BASE decisions, budget/stop criteria and rollback references.
- Add an experiment record template and integrate comparison metadata with existing Vault run events; preserve runtime schemas, outcome values and no-silent-learning rules.
- Attribute the Harness2 design inspiration without importing its runtime or claiming transferred benchmark gains. Structural validation and behavioral efficacy remain separate.

- Make short, verifiable tasks with project-owned plan/checkpoint/log files the default for work spanning sessions, quotas, models or agents.
- Save partial progress and observed verification results during work so another agent can resume from files.
- Reuse shared project state instead of requiring a formal Handoff Pack for every model or environment switch.
- Preserve authorization, active task ownership, privacy and the immutable AWA Vault; do not imply parallel execution or interrupt work when the user specifies a future preference.

## 0.4.0

- Replaced synchronized live SQLite as canonical shared state with an immutable event Vault.
- Added `LOCAL` and `SHARED_GOOGLE_DRIVE` persistence profiles.
- Added one-time first-run persistence bootstrap.
- Added ULID event IDs and sync-safe filenames.
- Added disposable local SQLite cache/index, rebuildable from events.
- Added compact indexes for cloud/token-efficient retrieval.
- Added explicit separation between global resource knowledge and local Device × Environment capability availability.
- Added Environment Capability Profiles with `last_verified` and optional session metadata.
- Added routing fallback: adapt locally or hand off to a known environment that has the required capability.
- Added local `awa_cli.py` commands for run lifecycle, environment probes, capability/Skill/pattern observations, compaction and targeted context queries.
- Parked the HTTPS Hub as a non-required future option; it is not part of the active v0.4 runtime.
- Preserved Handoff Pack, Task Signature, decomposition, execution-step routing, verification and learning principles from v0.3.x.
