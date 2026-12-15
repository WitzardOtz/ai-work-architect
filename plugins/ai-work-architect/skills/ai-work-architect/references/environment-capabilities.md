# Environment Capabilities & Probe Semantics

[English](environment-capabilities.md) | [Italiano](../docs/it/references/environment-capabilities.md)

## Session Verification Rule

An executable, connector, CLI flag, or subagent tool is treated as **AVAILABLE** only after passing an actual check in the current session—not merely because it exists in config, PATH, or an old Vault profile.

Keep distinction explicit:

- `documented` / `configured` / `exposed` vs `authorized` / `verified_in_session` / `actually_used`.
- Model and reasoning effort provenance: `suggested`, `requested`, `runtime_recorded`, `backend_verified`, `inherited`.
- **Capability statuses in Vault profiles**:
  - `AVAILABLE`: tested and working in the target session.
  - `AVAILABLE_WITH_APPROVAL`: works only after explicit user/sandbox approval (`UNVERIFIED` before approval).
  - `BLOCKED`: blocked by network, sandbox, permissions, or account policy.
  - `UNAVAILABLE`: missing from runtime/device.
  - `UNVERIFIED` / `UNKNOWN`: not checked yet in this session.

Store concise verification evidence in `evidence` (e.g., `"shell command executed successfully"`, `"connector returned 200"`, `"model selector not exposed"`).

## Real CLI Capability Probe (`detect_local_capabilities`)

`scripts/awa_vault.py` checks real execution behavior rather than trusting PATH/shutil alone:

- **Python**: verified via `sys.version`.
- **Shell**: runs a quick real subprocess probe (POSIX `/bin/sh -c true` or Windows `cmd.exe /c ver` / PowerShell) instead of reporting `shutil.which()` as live availability; marks `BLOCKED` or `UNAVAILABLE` if execution fails or times out.
- **Git / SQLite**: probes actual invocation/version rather than binary existence alone.
- **User Approvals**: sandbox exceptions or elevated write paths remain `AVAILABLE_WITH_APPROVAL` until granted.

## Runtime Control vs AWA Influence

AWA never invents runtime levers the host does not expose and adapts cleanly without CLI, shell, Python, SQLite, local filesystem, subagents, or Vault writes:

- In runtimes without per-subagent model/effort selection (or where subagents always inherit parent model), mark selection `INHERITED` or `UNAVAILABLE` rather than claiming differentiated execution happened.
- Where the host provides a native Orchestrator (planning/execution handoff or built-in workers), leverage native coordination instead of re-implementing parallel agent managers inside AWA.
- Without shell, CLI, local Vault, or telemetry (e.g., text-only chat, read-only connectors, or OpenAI Dots without local config), preserve decomposition, aggregation, and verification discipline purely in instructions without simulating unexecuted checks, Vault writes, or missing telemetry; isolate any AWA-spawned child processes via `AWAConfig.child_env()` and verify external runtime subagents independently.

## Known Alternate Environments (Compact View)

`query-context` returns compact summaries of other registered environments (`environment_key`, `known_available_tools`, `known_blocked_or_unavailable`, `supports_subagents`, `supports_shell`) instead of loading verbose full profiles unless `--full-profiles` is requested. Keep discovery proportional—do not run a full probe sweep for trivial direct tasks.
