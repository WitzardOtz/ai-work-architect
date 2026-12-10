# Persistence architecture

[English](persistence.md) | [Italiano](../docs/it/references/persistence.md)

## Principle

Canonical state must survive sessions without being loaded wholesale into the LLM context.

AWA uses an **immutable event Vault** as source of truth. SQLite is only a disposable local index/cache.

For guided configuration and adapter checks, read [first-run-setup.md](first-run-setup.md).

## First-run choice

Ask once whether the user wants cross-device / cross-environment continuity.

- **LOCAL**: canonical Vault on this device.
- **SHARED_GOOGLE_DRIVE**: canonical Vault in Google Drive; local clients use the synced filesystem and cloud clients use a verified Drive connector.
- **CUSTOM_SHARED**: future adapter.
- **DEGRADED**: configured canonical storage is not reachable from the current environment.

The user must be able to choose Local mode without being forced to connect a cloud drive.

## Event model

Every state transition is a new file. Never append to a shared file and never update an existing event.

Initial event types:

- `run.started`
- `run.recommended`
- `run.execution`
- `run.rerouted`
- `run.closed`
- `project.updated`
- `artifact.registered`
- `environment.profile_published`
- `capability.observed`
- `skill.observed`
- `pattern.observed`
- `event.retracted`

`project.updated` and `artifact.registered` are reserved names: the current CLI neither writes nor projects them. Readers keep event types they do not know and ignore them in their views, so an older version does not fail on events written by a newer one.

Event headers should remain compact:

```json
{
  "schema_version": "1.0",
  "event_id": "<ULID>",
  "occurred_at": "<UTC timestamp>",
  "event_type": "run.closed",
  "architect_version": "0.6.2",
  "environment": "claude-cowork",
  "device_id": "MY-PC",
  "run_id": "R_<ULID>",
  "project_id": "EXAMPLE_PROJECT",
  "task_family": "data_to_insight",
  "summary": "Network analysis accepted",
  "payload": {}
}
```

## File naming

Use only `[A-Za-z0-9._-]` in filenames. Never use raw ISO timestamps containing `:`.

Recommended form:

```text
<ULID>__<event_type>__<run_id>__<project_slug>__<environment_slug>.json
```

The semantic de-duplication key is `event_id`, not the filename.

## Event schema and validation

`schemas/event.schema.json` describes a valid event (JSON Schema, draft 2020-12). The CLI checks every event against the same rules before writing it. A writer without the CLI, such as a cloud agent creating files through a Drive connector, should check each new file before or right after uploading it:

```text
python scripts/awa_cli.py validate-event <event-file.json> [more files]
```

The command needs no configuration and no Vault. It also checks that the file name starts with `<event_id>__<event_type>__` and that the `YYYY/MM` folder matches `occurred_at`, and it reports the size and SHA-256 of each file. Two environments can compare the hashes to confirm they see the same bytes. Exit code 0 means every file is valid; 1 means at least one is not.

Where Python is unavailable, use the schema with any JSON Schema validator, or follow it by hand: `event_id` is a 26-character uppercase ULID, `occurred_at` is UTC ending in `Z`, `run_id` is null or `R_` plus a ULID, and the header has no fields other than those in the example above.

## Retracting an event

Events are never edited or deleted, including test events and mistakes. To take one out of every view, write an `event.retracted` event that names it:

```text
python scripts/awa_cli.py retract <event_id> --reason "interoperability test, not real evidence"
python scripts/awa_cli.py retracted
```

- The retracted file stays in the Vault, byte for byte; only the projections (run state, environment profiles, observations and the indexes built from them) leave it out. Retracting `run.started` removes the run; retracting `run.closed` reopens it.
- The retraction lives in the Vault itself, so every environment that reads the Vault applies it; it is not a private setting of one device.
- A reason is required. A retraction cannot itself be retracted; if a retraction was a mistake, record the facts again in a new event.
- Retract only with the user's consent and only for events that are not real evidence (tests, duplicates, clear mistakes). Do not retract evidence because it is unfavorable.
- The CLI retracts only events it can already see, so wait for synchronization before retracting an event written elsewhere. Versions before 0.6.2 do not know retractions and still show the retracted event.
- A writer without the CLI creates the retraction like any other event: `event_type` `event.retracted`, `run_id` null and a payload with `target_event_id` and `reason` (optionally `target_event_type`).

## Several environments on one device

One configuration file holds the Vault location, the cache and a default identity (`device_id`, `environment_id`). When several agents on the same device share it (Codex, Claude Code, Antigravity), each must still record events under its own environment. Override the identity for a call instead of creating or rewriting configurations:

```text
python scripts/awa_cli.py --environment-id antigravity-desktop status
python scripts/awa_cli.py --environment-id antigravity-desktop probe
```

Precedence, for each of `environment_id` and `device_id`: the option before the command (`--environment-id`, `--device-id`), then the environment variable (`AWA_ENVIRONMENT_ID`, `AWA_DEVICE_ID`), then the configuration file. The override applies to every command that writes or filters events, never changes the configuration file, and cannot be empty. `status` reports the identity in use and where each value came from (`identity_source`: `cli`, `env` or `config`). Init commands ignore overrides and set the stored identity with their own options.

Choose stable, descriptive identifiers (for example `antigravity-desktop`, `claude-code`, `codex-desktop`) and reuse them. The identity is never derived automatically: the same machine runs several agents. `status` may add a suggestion from recognized host variables (`host_hint`, currently Antigravity IDE's and CLI's) and an `identity_note` when it differs from the identity in use; treat it as a hint to confirm, not as proof. Host variables are undocumented, can change between versions and are sometimes shared by different hosts. Without a recognized host, there is no suggestion and the configured identity applies. Events already written keep the identity they were written with; a misattributed event can be retracted and recorded again.

## Local write safety

Local writers should write a `.tmp-*` file, flush/fsync it, then rename it into its unique final filename. Readers skip `.tmp-*` files.

## Indexes are projections

Files under `index/` are rebuildable and never canonical. Useful views include:

- `pending.json`
- `recent-runs.json`
- `environments.json`
- `capability-view.json`
- `patterns.json` (pattern and skill observations)
- `manifest.json`

Cloud readers should prefer an index/search first, then targeted event reads.

## SQLite cache

The cache is local, WAL-enabled and rebuildable from Vault events. It must not be placed in the shared/synced canonical folder.

Projected state does not depend on the order in which event files arrive: run state is derived from all events of the run seen so far, the most recently verified environment profile wins, and a retraction has the same effect whether it arrives before or after the event it retracts. A cache built by an older projection version is rebuilt automatically.

## Privacy

Default to metadata and references. Do not duplicate raw corpora, personal mail, sensitive datasets or full chat histories into the Vault merely for convenience.
