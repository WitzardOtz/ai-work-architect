# Cloud Storage & Connector Adapters (Read-Only & Recurring Fast-Path)

[English](cloud-adapters.md) | [Italiano](../docs/it/references/cloud-adapters.md)

## Cloud Vault Protocol

Cloud environments without local SQLite follow Progressive Enhancement:

1. Locate the Vault root (`meta/`, `events/`, `index/`).
2. Read compact indexes (`index/manifest.json`, `index/patterns.json`, `index/environments.json`, `index/recent-runs.json`) instead of scanning all raw event files.
3. Verify `manifest.json` freshness (`generated_at`); if recent `events/YYYY/MM/` files exist beyond `manifest.json` or an index is stale/missing, fetch only targeted canonical events rather than assuming index completeness.
4. Track retractions carefully: before acting on any indexed run, pattern, or strategy, confirm no recent `event.retracted` targets its `source_event_id`. If unreadable/corrupt events or indexes leave retractions unverifiable (`retractions_verifiable: false` or `PARTIAL_*`), preserve usable entries, surface the verification gap, and re-verify active strategies before blind Fast-Path reuse without blocking unrelated work.
5. If writes are unauthorized or the connector is read-only, declare `DEGRADED` (`persistence_policy: "NONE_OBSERVED"`) and list candidate lessons in the output instead of pretending writes succeeded.

## Recurring Strategy Fast-Path (Efficiency Goal, Never Blind Skip)

Recurring workflows (`strategy.<slug>`, e.g., daily briefings or scheduled pipelines) use an approved validated strategy to minimize Vault round-trips during ordinary executions:

- **Targeted check (1–2 lightweight reads when indexes are fresh):** load the latest matching strategy entry (and check recent retractions/errors for that slug) instead of full Vault discovery, public registry pulls, and detailed pre-budgets.
- **Persistence under Fast-Path:** use `persistence_policy: "EXCEPTION_OR_MILESTONE"` where supported and authorized—emit lightweight exception/failure/milestone records or periodic summaries without cluttering Drive with redundant events unless quality degrades or an exception occurs. Notice: when writes are disabled (`NONE_OBSERVED`), progressive quality drift cannot be persisted automatically and must be surfaced explicitly.
- **Mandatory Re-Evaluation Triggers:** exit Fast-Path immediately and re-plan/verify when any material condition changes:
  1. Goal, deliverables, or quality criteria change.
  2. Input volume shifts materially or inputs are missing/unavailable.
  3. Available model, environment capabilities, or connector permissions change.
  4. The strategy was retracted/revoked, repeated errors occurred, or recent index/event anomalies appear.
  5. Evidence is stale or missing verification confidence.

## Creating Canonical Event Files Without the CLI

Follow `schemas/event.schema.json`: `schema_version: "1.0"`, ULID filename `<ulid>__<event_type>__<run_slug>__<project_slug>__<env_slug>.json`, write once atomically, never mutate historical files.
