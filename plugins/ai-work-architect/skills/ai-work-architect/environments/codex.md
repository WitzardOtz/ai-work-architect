# Codex environment profile

[English](codex.md) | [Italiano](../docs/it/environments/codex.md)

Last reviewed: 2026-11-12.

When Codex runs locally with shell/filesystem access, prefer the local AWA CLI and a Google Drive for Desktop-synced Vault. A Codex session that does not run on the user's device is a cloud environment for AWA; follow the cloud adapter pattern there.

Verify rather than assume:

- Python runtime;
- repository/filesystem access;
- Google Drive mount path;
- installed Skills/tools;
- subagent or multi-agent availability;
- models offered and whether reasoning effort can be set or changed in the session;
- test/build runtimes.

Coding and test execution are separate capabilities from generic reasoning. Route deterministic tests to the environment that can actually execute them.

## 0.8.0 Routing and Subagent Notes

- **Subagent inheritance & cost**: Do not launch separate workers for trivial microtasks that inherit the parent model without cost advantage; evaluate batching, `N:1_merged`, or deterministic Python transforms first at the Pre-Delegation Routing Gate.
- **Read-only inspection**: Use `python scripts/awa_cli.py --read-only --vault <path> query-context` when auditing a shared Vault without altering config or SQLite state.
