# Changelog

[English](CHANGELOG.md) | [Italiano](docs/it/CHANGELOG.md)

## Unreleased

Changes on `main` after the v0.7.0 tag. The version number stays 0.7.0; the published v0.7.0 packages are unchanged.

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
