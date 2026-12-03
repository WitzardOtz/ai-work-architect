# Cloud adapters

[English](cloud-adapters.md) | [Italiano](../docs/it/references/cloud-adapters.md)

A cloud client may not have local shell/filesystem access. Shared persistence therefore depends on a **verified cloud connector** to the same Google Drive Vault.

## Read pattern

1. retrieve/search `AWA/index/` first;
2. select only the relevant run/project/environment/capability records;
3. read a few targeted immutable event files if more detail is needed;
4. never enumerate/read the entire Vault into context.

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
