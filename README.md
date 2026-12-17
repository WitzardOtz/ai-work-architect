# AI Work Architect v0.8.0-rc4

[English](README.md) | [**Italiano**](README_IT.md)

Describe the outcome you want. AI Work Architect (AWA) helps your agent organize the work, choose available tools and check the result.

## Start here

**Testing RC4? Use the Preview column.** For everyday use choose stable 0.7.1. Both versions use the same filenames. Download just the one you need.

## Get the skill

| Where will you use AWA? | Stable | Preview |
|---|---|---|
| ChatGPT / Dot · Claude | [Download 0.7.1](https://github.com/WitzardOtz/ai-work-architect/releases/download/v0.7.1/ai-work-architect-skill.zip) | [Download 0.8.0-rc4](https://github.com/WitzardOtz/ai-work-architect/releases/download/v0.8.0-rc4/ai-work-architect-skill.zip) |
| Codex | [Download 0.7.1](https://github.com/WitzardOtz/ai-work-architect/releases/download/v0.7.1/ai-work-architect-codex-plugin.zip) | [Download 0.8.0-rc4](https://github.com/WitzardOtz/ai-work-architect/releases/download/v0.8.0-rc4/ai-work-architect-codex-plugin.zip) |
| Antigravity · Windows | Plugin folder · [0.7.1](https://github.com/WitzardOtz/ai-work-architect/archive/refs/tags/v0.7.1.zip) | Plugin folder · [0.8.0-rc4](https://github.com/WitzardOtz/ai-work-architect/archive/refs/tags/v0.8.0-rc4.zip) |

1. **ChatGPT / Dot** · In ChatGPT open **Plugins → Skills → Add → Upload from your computer** and select the skill ZIP without extracting it. In Dot check that AWA is available in your current context.
2. **Claude** · Open **Plugins → Add → Upload plugin** and upload the skill ZIP. If you see **Customize**, use **Skills → + → Create skill → Upload a skill**.
3. **Codex** · Open **Customize → Plugins → Add** and choose the plugin ZIP upload option. See the guide for the marketplace route.
4. **Antigravity on Windows** · Extract the archive you chose. Copy only the inner `plugins/ai-work-architect/` folder to `%USERPROFILE%\.gemini\config\plugins\`. Restart and check **Plugins → Installed**. Already have AWA? Read the [migration steps](environments/antigravity.md) first.

## Guided first use

Check that **AI Work Architect** is enabled. Select it in chat if your app allows it and try this message.

> Use AI Work Architect. Read the version from SKILL.md and tell me what it is. If you cannot verify it, say so. Help me plan a 30-minute meeting to decide the budget for our next event. Leave memory unconfigured for now.

If you chose the preview, look for **0.8.0-rc4**. You can start without Python, Google Drive or persistent memory (Vault).

**[Practical guide and troubleshooting](USER_GUIDE_EN.md#1-install-and-start)** · [All releases](https://github.com/WitzardOtz/ai-work-architect/releases) · [Documentation](docs/README.md)

## Preview release — v0.8.0-rc4 (pre-release, Release Candidate), 15 December 2026

This is a release candidate published for a small group of users while the behavioural validation campaign is in progress. Version 0.7.1 remains the last stable release.

- **Pre-Delegation Routing Gate & aggregation**: separates logical decomposition from execution grouping, evaluating reduction, deduplication, deterministic scripts, homogeneous batching (`N:1_merged`), routine/exception separation, and delegation fixed overhead before spawning calls or subagents. Choosing not to delegate is explicitly supported.
- **Budget ↔ Actual reconciliation**: additive `SUMMARY` (`SUMMARY_UNLINKED`) and `STEP_RECONCILED` payload conventions (`plan_id`, `step_id`, `exec_id`, `linked_step_ids`, `relation_to_plan`, `removed_step_ids`, separated telemetry provenance) plus semantic validation and `0/N` false-completion protection.
- **Truly read-only CLI (`--read-only`, `--vault`)**: zero-write, zero-SQLite `ReadOnlyVaultReader` reporting `_read_meta.completeness` (`COMPLETE` vs `PARTIAL_INDEX_ONLY`) and `late_events_detected` for delayed cloud-synced events.
- **Cross-cutting retrieval & qualitative evidence gate**: `query-context` (`--query`, `--full-profiles`, `environment_lessons` grouped by `(pattern_id, environment_key)` preserving conflicts, `evaluative_run_counts` separating `INCONSISTENT` runs and positive maturity from precautionary negative signals) plus `ReadOnlyVaultReader` anomaly reporting (`retractions_verifiable`), recurring strategy Fast-Path checks, and real subprocess shell probing.

### v0.7.1, 10 December 2026

- Antigravity Desktop, IDE and CLI: native plugin installation verified on Windows 11 (one installation serves all three), with a safe migration from the older skill installation. See the [Antigravity profile](environments/antigravity.md).
- Knowledge reuse: lessons recorded in one environment (restrictions, failures, solutions, conditions) are returned to the others by `query-context` and `index/patterns.json`, with who recorded them and which environment they apply to. See [logging and learning](references/logging-learning.md).
- Several agents on one device can share one configuration and Vault and still record events under their own environment (`--environment-id` or `AWA_ENVIRONMENT_ID`). See [persistence](references/persistence.md).
- The skill description is now under 500 characters, the limit for ChatGPT skills; the package check enforces it.

### v0.7.0, 9 December 2026

- One repository, three plugin catalogs: a GitHub marketplace for Claude Code, the existing Codex marketplace, and a manifest for Antigravity CLI, all generated from the same skill sources. See [Get the skill](#get-the-skill).
- Installation from GitHub is verified in the Codex desktop app; Claude Code and Antigravity installations are not yet tested in the real clients.

### v0.6.2, 3 December 2026

- Take a test or mistaken event out of every view with a retraction, without editing or deleting the Vault file (`retract`). Cloud agents can check the events they write against the new public [event schema](schemas/event.schema.json) with `validate-event`. See [persistence](references/persistence.md).
- New environment profile for [OpenAI dots](environments/dots.md).

### v0.6.1, 19 November 2026

- Ready-made packages for each environment, attached to every release: one for Codex, with a manifest that shows the right version, and one for Claude, Claude Code, Antigravity and other agents. See [Get the skill](#get-the-skill).

- Paired English/Italian README, practical guides, skill instructions, operational references, environment notes and templates. Machine identifiers remain unchanged; the official Apache legal text is accompanied by explanations in both languages.

- Short, verifiable tasks with project-owned plans, checkpoints and work logs let another agent resume without reconstructing chat history or requiring a formal handoff. See [the project work template](templates/project-work.md).
- Optional [controlled improvement](references/controlled-improvement.md) compares a recoverable baseline with bounded candidates, uses separate validation cases, and records explicit decisions and stopping criteria. See [the experiment template](templates/improvement-experiment.md).
- AWA reads the public [resource registry](https://github.com/WitzardOtz/awa-resource-registry) before naming a model: what exists and what others measured, dated and sourced. Your Vault decides what worked for you; see [how the two combine](references/resource-registry.md).
- Model and tool knowledge is treated as perishable: AWA checks what the current environment offers before naming a resource, and the [observation commands](references/logging-learning.md) that build its evidence are documented.
- Environment profiles for Claude, Codex and Antigravity were reviewed and dated; `SKILL.md` now references the CLI and every supporting file.
- All changes are listed in [CHANGELOG.md](CHANGELOG.md). Structural checks and runtime tests pass; comparative behavioral efficacy has not yet been established.

## Company context setup

Ask AWA: **"Help me configure our company context"** (or in your preferred language). AWA guides you through selecting an organization and scope, connecting existing documents or building a profile, separating policies from preferences, reviewing gaps, and confirming the profile to use. Existing healthy project bindings are reused.

The [conversational wizard](references/organization-context-setup.md) works with selected local files or supported connected storage; Google Drive is optional. Private profiles and source indexes stay outside this public package. AWA retrieves only relevant material and uses applicable constraints when planning work and selecting tools. The workflow does not implement access control or guarantee compliance, and the current CLI does not automatically load these agent-managed profiles.

After the first reusable company setup, AWA gives the configurator a message to copy to colleagues, including the shared profile reference and an existing-context setup instruction. Each colleague verifies their own access; messages and permissions are not sent or changed automatically.

Reusable templates: [organization profile](templates/organization-profile.md), [source index](templates/organization-sources.md), and [scoped context binding](templates/context-bindings.example.json). No real company data is included.

## What changed in v0.4

The major change is persistence and environment awareness.

### 1. Immutable AWA Vault

AWA no longer treats a synchronized SQLite file as canonical. Canonical state is now a set of **immutable event files**.

- In `LOCAL` mode, the Vault lives on one device.
- In `SHARED_GOOGLE_DRIVE` mode, the Vault lives in a Google Drive folder and can be synchronized locally with Google Drive for Desktop and accessed by cloud environments that have a verified Drive connector.
- SQLite remains a **disposable local cache/index**, rebuildable from events.

### 2. Knowledge is global; availability is local

AWA separates:

- **global resource knowledge** — what has been learned about models/tools/Skills across environments;
- **Environment Capability Profiles** — what is actually available on this device/client/session;
- **resource performance evidence** — how configurations performed, segmented by environment.

A task may therefore be routed locally or handed off to another known environment.

### 3. First-run bootstrap

On first use, AWA asks once whether persistence should be local-only or shared across devices/environments.

Recommended shared architecture:

```text
ChatGPT / Claude / Codex / Antigravity
                  │
                  ▼
           Google Drive /AWA
          immutable event Vault
                  │
        ┌─────────┴─────────┐
        │                   │
 local device cache   cloud selective reads
  disposable SQLite      via connector
```

## Installable package

The installed folder must be named `ai-work-architect`, matching the `name:` in `SKILL.md`. Both release packages are built by:

```bash
python scripts/build_release.py
```

It writes `dist/ai-work-architect-skill.zip` and `dist/ai-work-architect-codex-plugin.zip`. The Codex package adds `.codex-plugin/plugin.json`, whose `version` comes from the code, so Codex shows the right version. Only the package files are included; private configuration, Vault data and caches are never packaged.

## Local CLI

The local adapter is `scripts/awa_cli.py` and uses only the Python standard library.

### Initialize local mode

```bash
python scripts/awa_cli.py init-local \
  --device-id MY-PC \
  --environment-id antigravity-local
```

### Initialize shared Google Drive mode

```bash
python scripts/awa_cli.py init-shared \
  --device-id MY-PC \
  --environment-id antigravity-local \
  --vault "G:/My Drive/AWA"
```

Use the actual local path created by Google Drive for Desktop.

### Open / inspect / close a run

```bash
python scripts/awa_cli.py run-start \
  --project-id EXAMPLE_PROJECT \
  --task-family data-to-insight \
  --description "Interpret network metrics and identify hypotheses"

python scripts/awa_cli.py pending --project-id EXAMPLE_PROJECT

python scripts/awa_cli.py close-latest \
  --project-id EXAMPLE_PROJECT \
  --outcome FIRST_PASS_ACCEPTED
```

### Publish current environment capabilities

```bash
python scripts/awa_cli.py probe
```

Additional verified capabilities can be supplied as JSON:

```bash
python scripts/awa_cli.py probe --extra '{"subagents":{"status":"AVAILABLE"}}'
```

### Compact / publish indexes

```bash
python scripts/awa_cli.py compact
```

This generates rebuildable views under `AWA/index/` such as `pending.json`, `recent-runs.json`, `environments.json` and `capability-view.json`. Event files remain the source of truth.

### Record and query evidence

```bash
python scripts/awa_cli.py observe-capability \
  --resource-id EXAMPLE_MODEL \
  --task-family data-to-insight \
  --capability long-context-synthesis \
  --assessment ADEQUATE --confidence LOW --evidence-type run

python scripts/awa_cli.py query-context --task-family data-to-insight
```

Run events alone do not build resource knowledge; observations do. See [logging and learning](references/logging-learning.md).

### Inspect and repair

```bash
python scripts/awa_cli.py --version
python scripts/awa_cli.py status
python scripts/awa_cli.py env-list
python scripts/awa_cli.py rebuild-cache
```

Every command accepts `--help`. A missing configuration or invalid input produces a one-line error and exit code 2.

## Vault layout

```text
AWA/
├── events/
│   └── YYYY/MM/<ULID>__<event_type>__<run>__<project>__<environment>.json
├── index/
│   ├── pending.json
│   ├── recent-runs.json
│   ├── environments.json
│   ├── capability-view.json
│   └── manifest.json
└── meta/
```

Do not append to shared files and do not modify existing event files. A new fact/state transition creates a new event.

## Cloud environments

A cloud environment does **not** need local SQLite. It should:

1. verify that the shared Google Drive Vault is reachable;
2. read compact indexes/search first;
3. retrieve only the few event files relevant to the current decision;
4. write new immutable event files through its Drive connector if that connector supports file creation;
5. otherwise mark persistence `DEGRADED` rather than pretending a write succeeded.

See `references/cloud-adapters.md`.

## Multi-device safety

The event model is intentionally sync-friendly:

- one new file per event;
- unique ULID event IDs;
- safe filename charset;
- no shared database locks;
- no shared append-only ledger;
- duplicate Drive objects are deduplicated by `event_id` when indexed;
- `.tmp-*` files are ignored by readers.

## Tests

```bash
python tests/smoke_test.py
python tests/l4a_test.py
python tests/reconciliation_test.py
python tests/regression_test.py
python tests/package_check.py
```

Expected:

```text
AWA v0.8.0-rc4 smoke test: PASS
AWA L4a knowledge reuse: PASS (automated checks)
AWA v0.8.0-rc4 reconciliation test: PASS
AWA v0.8.0-rc4 regression test: PASS
AWA v0.8.0-rc4 package check: PASS
```

The first two exercise the runtime in temporary folders. The third checks the package structure: frontmatter, local links, language pairs and version consistency.

## Design status

v0.4 freezes the main architecture for real-world testing. Further changes should be driven primarily by closed runs and actual environment failures rather than additional speculative design.

## License

See the [English explanation](docs/LICENSE_EN.md) or [Italian explanation](docs/it/LICENSE.md); the complete legal license is the unchanged English text in `LICENSE`.

Copyright 2026 WitzardOtz.

AI Work Architect instructions, scripts, references and templates in this repository are licensed under the [Apache License 2.0](LICENSE).

The license applies to the distributed AWA package; it does not license users' private configuration, Vault contents, company documents or other user-provided materials. Third-party materials retain their own terms.
