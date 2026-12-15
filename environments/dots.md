# OpenAI dots environment profile

[English](dots.md) | [Italiano](../docs/it/environments/dots.md)

Last reviewed: 2026-12-03. Evidence: one interoperability test run by the maintainer, plus OpenAI's announcement of dots (29 September 2026). Re-verify after product changes.

dots are OpenAI's always-on agents. They are reached through ChatGPT (and, according to OpenAI, Slack and Teams), work on their own cloud computer and browser, connect to apps through plugins, and act within rules that decide when they proceed and when they ask for approval. For AWA, a dot is a **cloud environment**: it does not see the user's local Vault folder or configuration unless that access has been verified in the session.

## Verified in the test

- It read the installed AWA skill and reached the public resource registry.
- Through a Google Drive connector it listed the shared Vault folders, decoded an existing event and, after explicit authorization, created a month folder and one new event file, then read it back with an identical size and SHA-256. A separate tool confirmed the file metadata.
- Its cloud computer reported a working shell, Python and Git. No local AWA configuration was present, so the CLI could not open the Vault there.
- A generic Drive search returned no JSON files, while listing the folder directly worked.

## Not verified

- That a file written by a dot reaches the user's computer through synchronization, and the reverse direction.
- Access to the user's own computer, even where the product offers it.
- Behavior across sessions and any recurring work for AWA.

## How to use AWA here

- Follow [cloud-adapters.md](../references/cloud-adapters.md): list folders directly instead of trusting search, write one new event per file, read it back and compare the hash.
- Because Python is available, check each event with `python scripts/awa_cli.py validate-event <file>` before uploading; it needs no Vault configuration.
- A dot can act on its own initiative. Its own approval rules do not replace AWA's: write to the Vault only within a permission the user gave for that write, create folders only when authorized, and do not start recurring work or record observations the user has not confirmed.
- Use a separate test Vault for interoperability tests. If a test event lands in the real Vault, retract it with `event.retracted` after the user agrees (see [persistence.md](../references/persistence.md)).
- Report capabilities separately: reading metadata, downloading, creating folders, uploading, reading back and synchronization are distinct, and one does not imply another.

## 0.8.0 Fast-Path and Read-Only Notes

- **Progressive Enhancement (Level 1 + Connector)**: Operate seamlessly even without shell, local Python, SQLite, or subagent model selectors. Prefer targeted index lookups (`index/manifest.json`, `index/patterns.json`) before reading raw canonical files.
- **Recurring Fast-Path**: On scheduled Dots using validated strategies (`strategy.<slug>`), verify freshness and retractions lightly (`1–2` targeted reads when indexes match) instead of scanning the entire Vault; re-evaluate immediately on goal, volume, source, quality, revocation, or error shifts.
- **Persistence honesty**: Use `EXCEPTION_OR_MILESTONE` only when connector writes are permitted; if writes are unauthorized or read-only, declare `DEGRADED` (`NONE_OBSERVED`) and list candidate lessons cleanly in output.
