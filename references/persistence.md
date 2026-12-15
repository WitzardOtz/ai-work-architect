# Persistence, Read-Only Consultation, and Sync-Safe Event Model

[English](persistence.md) | [Italiano](../docs/it/references/persistence.md)

## Design Principle

Events are immutable facts (`vault/events/YYYY/MM/<ulid>__<type>__...json`). Local SQLite (`cache/awa.sqlite`) and compact indexes (`vault/index/*.json`) are disposable projections derived from events—never shared directly across devices.

## Truly Read-Only Consultation (`--read-only`)

Use `--read-only` (and optional `--vault <path>` without a config file) whenever inspecting a Vault or checking context without mutating state:

```bash
python scripts/awa_cli.py --read-only --vault /path/to/vault query-context --query "<topic>"
```

Guarantees enforced by `ReadOnlyVaultReader`:

1. Zero file or directory creation, zero `config.json` initialization, zero writes to `events/`, `index/`, or `meta/`.
2. Zero SQLite connections opened and zero `.sqlite` / `-wal` / `-shm` artifacts created (`_read_meta.sqlite_touched: false`).
3. Projects immutable events directly in memory, applies retractions, preserves forward compatibility for unrecognized future `event_type` envelopes, and reports exact completeness in `_read_meta`:
   - `COMPLETE` (`completeness_scope: "local_vault_events_only"`): zero local read/parse/structural/duplicate anomalies (`retractions_verifiable: true`; note this still does not guarantee un-synced remote devices have pushed everything).
   - `PARTIAL_INDEX_ONLY` / `PARTIAL_CORRUPT_INDEX`: when `--index-only` is passed, `events/` is absent, or indexes fail parsing (`retractions_verifiable: false`).
   - `PARTIAL_UNREADABLE_EVENTS` / `PARTIAL_INVALID_EVENTS` / `PARTIAL_CONFLICTING_DUPLICATES` / `PARTIAL_MIXED_ANOMALIES`: valid events stay queryable, compact `anomalies` counts and `suspected_retraction_files_affected` are reported, and `retractions_verifiable: false` triggers `requires_current_verification: true` on returned lessons without halting unrelated tasks.
4. Tracks sync lag via `_read_meta.index_lag_events` and `_read_meta.late_events_detected` (events with `occurred_at <= manifest.generated_at` missing from compacted indexes due to delayed cloud sync).

Any write or initialization command (`init-local`, `init-shared`, `run-start`, `run-recommend`, `run-execution`, `run-reroute`, `run-close`, `record-feedback`, `close-latest`, `observe-*`, `probe`, `compact`, `rebuild-cache`, `retract`) is rejected cleanly before any disk/SQLite call with exit code `2` when `--read-only` is set (whether placed before or after the subcommand).

## Path Precedence, Alternative Configs & Binding Isolation (`--isolated-root`, `AWA_CONFIG_PATH`)

Deterministic precedence: explicit CLI flag (`--config`, `--vault`, `--cache-db`, `--isolated-root`) > session environment variable (`AWA_CONFIG_PATH`, `AWA_ISOLATED_ROOT`) > saved config file > ordinary user defaults (`~/.ai-work-architect/`).

- **Alternative configuration vs mandatory isolation**: Passing `AWA_CONFIG_PATH` / `--config` alone selects an **alternative configuration** (`config_selection_mode: "ALTERNATIVE_CONFIG"`, `isolation_mode: "ORDINARY"`) which may legitimately point to an external shared Vault while still anchoring omitted/null `cache_db` under `<config_dir>/.awa-cache/`. Binding perimeter containment applies when `--isolated-root`, `AWA_ISOLATED_ROOT`, or `isolated_root` in config is active (`isolation_mode: "ISOLATED"`, `perimeter_enforced: true`).
- **Binding isolation perimeter**: Active isolation confines config, `vault_root`, `events/`, `index/`, `meta/`, `cache_db`, and SQLite `-wal`/`-shm` sidecars within `isolated_root` (`IsolationViolationError` on escape). Relative config paths resolve against `config_path.parent`; conflicting global/subcommand flags or attempts to widen/escape isolation are rejected (`exit 2`).
- **No silent global fallback**: When an isolated target config/Vault is missing or invalid, AWA never reads or initializes `~/.ai-work-architect/`; pass `--allow-degraded` on read commands to receive an `UNAVAILABLE` diagnostic so primary work can proceed without persistence.
- **Child processes**: `AWAConfig.child_env()` propagates `AWA_CONFIG_PATH`, `AWA_ISOLATED_ROOT`, and session identity overrides to AWA subprocesses. Externally launched runtime subagents must be verified independently in-session.

### Isolated Experimental Environment Setup & Verification

Initialize and verify an isolated experimental perimeter in two CLI steps before running any work:

```bash
python scripts/awa_cli.py --isolated-root <box> --config <box>/cfg.json init-local --device-id EXP --environment-id exp-env
python scripts/awa_cli.py --isolated-root <box> --config <box>/cfg.json --read-only status
```

Confirm in the `status` JSON that `isolation_mode == "ISOLATED"`, `perimeter_enforced == true`, `read_only == true`, and that `config_path`, `isolated_root`, `vault_root`, `index_root`, and (when read-write) `cache_db` all reside inside `<box>`, while noting `child_process_propagation` limits for external runtime workers.

## Shared Config & Agent Identity Safety

Multiple agents on one PC can share `~/.ai-work-architect/config.json` and one synced Vault safely:

- Always run `python scripts/awa_cli.py --read-only status` first (or `status` when read-write). Check `host_hint` and `identity_note`.
- If `config.json` points to another agent, pass `--environment-id <agent-id>` before the subcommand or set `AWA_ENVIRONMENT_ID=<agent-id>` for the session rather than overwriting config.

## Schema & Payload Conventions (`0.8.0`)

`schemas/event.schema.json` remains `schema_version: "1.0"`. New 0.8.0 reconciliation fields are additive and backward-compatible with legacy `0.7.1` events:

- **`plan_id` & `planned_steps[]`**: `step_id`, logical unit estimate, candidate resource/aggregation, expected check.
- **`reconciliation_level`**: `SUMMARY` (`relation_to_plan: "SUMMARY_UNLINKED"` when no step plan exists) or `STEP_RECONCILED`.
- **`STEP_RECONCILED`**: `reconciles_plan_id` links back to `plan_id`, mapping `executed_units[].exec_id` to `planned_steps[].step_id` via `linked_step_ids[]`, setting explicit `relation_to_plan` (`1:1`, `1:N_split`, `N:1_merged`, `N:M_restructured`, `ADDED_UNPLANNED`, `REPLACED`, `REWORK`, `SUMMARY_UNLINKED`), `removed_step_ids[]`, `attempt`, and separated `telemetry` provenance (`MEASURED`, `ESTIMATED`, `INFERRED`, `UNAVAILABLE`).
- **`persistence_policy`**: `FULL`, `EXCEPTION_OR_MILESTONE`, or `NONE_OBSERVED`.
- **Event & lifecycle integration**: `run.execution` records actual execution steps (`recommended_configuration` stays separate from `actual_configuration`), `run.rerouted` tracks plan revisions (`previous_plan_id` → `new_plan_id`, `affected_step_ids`, keeping initial `recommended` plan intact), and operational projections (`AWAVault._reproject_run` and `ReadOnlyVaultReader`) compute `reconciliation_status` (`VERIFIED`, `SUMMARY_VERIFIED`, `PARTIAL`, `HISTORICAL_UNVERIFIED`, `INCONSISTENT`) automatically across quantitative delivery (verifying explicit/reused outputs against claimed coverage without waiving gaps on `deduplication_applied` or `reused_results_count: 0`) and telemetry scope/convention bounds. `ReadOnlyVaultReader` reuses canonical payload checks on known event types (tracking invalid retractions under `invalid_retraction`) while keeping valid early retractions and future unknown `event_type`s intact.

## Semantic Safeguards

- Reject `verification_results.execution_status: "COMPLETED"` when `completeness_ratio` matches `"0/N"` or when `process_executed` / `output_produced` is `false`; never infer delivery from `output_produced: true` or technical pass without an identifiable check and supporting evidence (`REPORTED_UNVERIFIABLE` otherwise). Keep caller-declared `acceptance` provenance distinct from independently verifier-confirmed acceptance (`CONFIRMED_HUMAN_ACCEPTED` vs `UNVERIFIED_ATTESTATION_CLAIM` / `MODEL_REPORTED_UNVERIFIED` / `SOURCE_REFERENCED_UNVERIFIED` / `NO_HUMAN_FEEDBACK`).
- Reject negative token counters/durations and `cached_input_tokens > input_tokens` under `codex_cached_included_in_input`.
- Do not fabricate monetary conversions from token counts without a verified applicable rate.
- Retract mistaken or test events only with user consent via `python scripts/awa_cli.py retract --event-id <ulid> --reason "<why>"`.
