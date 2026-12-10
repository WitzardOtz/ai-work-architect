# Cloud adapters

[English](cloud-adapters.md) | [Italiano](../docs/it/references/cloud-adapters.md)

A cloud client may not have local shell/filesystem access. Shared persistence therefore depends on a **verified cloud connector** to the same Google Drive Vault.

## Read pattern

1. retrieve/search `AWA/index/` first;
2. select only the relevant run/project/environment/capability records;
3. read a few targeted immutable event files if more detail is needed;
4. never enumerate/read the entire Vault into context.

### Reading lessons

Lessons (pattern and skill observations) are in `index/patterns.json`, one entry per observation with `source_event_id`, `outcome`, `applies_when`, `notes`, `lesson`, `environment_key` (the environment the lesson is about) and `recorded_by` (who recorded it).

1. Read `index/patterns.json` and `index/manifest.json`.
2. Apply retractions: list the `event.retracted` events (file names contain `__event.retracted__`) and drop every entry whose `source_event_id` is a retracted `target_event_id`. The index may predate a retraction.
3. The index may also predate new lessons: if the answer needs the latest ones, also read the `pattern.observed` and `skill.observed` events that occurred after `generated_at` in the manifest (file names start with the event's ULID, which sorts by time).
4. If `patterns.json` is missing, read the `pattern.observed` and `skill.observed` events directly, then apply step 2.
5. Filter by task family (stored in lowercase, spaces and hyphens as `_`) and by `environment_key`; keep the provenance when reporting a lesson.

## Write pattern

When the connector supports file creation:

1. build the event following `schemas/event.schema.json` and, where Python is available, check it with `python scripts/awa_cli.py validate-event <file>` before uploading;
2. create one new immutable JSON event file under `events/YYYY/MM/`, named `<event_id>__<event_type>__<run_id or no-run>__<project or no-project>__<environment>.json`;
3. use a newly generated unique `event_id`/ULID;
4. do not edit or append to an existing event file; to undo a test or a mistake, write an `event.retracted` event (see [persistence.md](persistence.md));
5. read the file back after uploading and compare its size and SHA-256 with what was written; if the upload result is unclear, look for the `event_id` before writing again, so a retry does not create a second event;
6. create a missing month folder only if the user has authorized it;
7. do not update the shared indexes from cloud unless the environment can do so safely; indexes can lag and remain rebuildable.

If the connector cannot create the event file, persistence is `DEGRADED`. Do not claim the run was logged cross-session.

## Connector differences

Connector capabilities vary by product and can change. Verify actual support for create/search/read at runtime instead of hardcoding assumptions.

Keep these apart when reporting what works: reading file metadata, downloading content, creating a folder, uploading a file, reading it back, and the file reaching other devices through synchronization. An empty search result does not prove the Vault is empty: some connectors do not index JSON files, so list the folder directly before concluding.
