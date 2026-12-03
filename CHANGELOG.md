# Changelog

[English](CHANGELOG.md) | [Italiano](docs/it/CHANGELOG.md)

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
