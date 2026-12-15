# Testing AI Work Architect

[English](testing.md) | [Italiano](../docs/it/references/testing.md)

All Python tests must run in isolated temporary vaults and leave global user config (`~/.ai-work-architect/config.json`) and any operational Vault completely untouched.

## Deterministic Local Suites

Run from repository root:

```bash
python tests/smoke_test.py
python tests/l4a_test.py
python tests/reconciliation_test.py
python tests/regression_test.py
python tests/package_check.py
```

Notice what each suite verifies:

- **`smoke_test.py`**: end-to-end event lifecycle (`run.started`, `run.recommended`, `run.execution`, `run.rerouted`, `run.closed`), projection, compaction, retraction, and shared config override safety.
- **`l4a_test.py`**: cross-environment knowledge reuse (`query-context`, `index/patterns.json`, simulated cloud reader fallback, retractions, and recurring strategy Fast-Path lookup).
- **`reconciliation_test.py`**: `SUMMARY` (`SUMMARY_UNLINKED`) vs `STEP_RECONCILED` payload semantics, `N:1_merged`, `1:N_split`, `REPLACED`, `REWORK`, `ADDED_UNPLANNED`, `removed_step_ids`, negative rejection cases, and `0.7.1` legacy backward compatibility.
- **`regression_test.py`**: real subprocess shell capability probe, `--read-only --vault` zero-write & zero-SQLite guarantees, delayed-sync late event detection, `(pattern_id, environment_key)` grouping with conflicting outcomes, evaluative vs non-evaluative run counts, and `run.execution` vs `run.rerouted` separation.
- **`package_check.py`**: `SKILL.md` frontmatter (`<= 500` chars) and body (`<= 360` lines) limits, EN/IT heading and code-block parity, CLI command references, manifest/version alignment, and privacy hygiene.

## L4b Behavioral & Connector Validation (Manual / Separate Gate)

Deterministic suites prove local code and static packaging—they do **not** establish real LLM spontaneous activation, runtime sub-delegation savings, or live connector behavior (e.g., OpenAI Dots over Google Drive). Run real behavioral probes only in explicitly authorized isolated test environments.
