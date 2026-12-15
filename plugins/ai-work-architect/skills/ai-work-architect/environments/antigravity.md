# Antigravity environment profile

[English](antigravity.md) | [Italiano](../docs/it/environments/antigravity.md)

Last reviewed: 2026-12-09. Evidence: installation and Vault tests in Antigravity Desktop and Antigravity IDE on Windows 11 (9 December 2026), and Google's plugin documentation. Re-verify after product changes.

Antigravity comes as a desktop app (Antigravity Desktop), an editor (Antigravity IDE) and a command-line tool (Antigravity CLI, `agy`); its agents can also run remotely in the cloud. Treat each as a separate environment with its own `environment_id`, for example `antigravity-desktop`, `antigravity-ide`, `antigravity-cli`. Identify which before routing: a remote agent has no local filesystem, PowerShell or locally synced Vault unless verified, and is a cloud environment for AWA.

## Capabilities observed (Windows 11, 2026-12-09)

Antigravity Desktop, exercised with AWA:

- AWA 0.7.0 loaded as a native plugin, with its version, logo and the `/ai-work-architect` command shown in the app;
- shell commands through PowerShell, Python 3.14 and SQLite: the AWA CLI read an existing shared Vault and wrote one event that passed `validate-event`;
- local filesystem and a Google Drive for Desktop folder holding the Vault.

Antigravity IDE, exercised with AWA:

- the same global plugin installation as Desktop: both loaded the same `SKILL.md`, version 0.7.0, with no second installation;
- the AWA Python CLI ran and read the shared Vault; no event was written in that check.

Reported in the environment inventory, not exercised with AWA: Git, subagents, a browser subagent, web search, image generation, artifacts and MCP servers.

Antigravity CLI 1.5.27, exercised with AWA from a Windows Command Prompt:

- the executable was in Antigravity's own folder (`%USERPROFILE%\.gemini\bin\agy.exe`) and not on the PATH, so it was run with its full path;
- `agy plugin list --json` listed `ai-work-architect` as enabled, version 0.7.0, with its skill, from the same global plugins folder used by Desktop and IDE;
- in an interactive session, `/ai-work-architect:ai-work-architect` invoked AWA, which reported version 0.7.0, healthy shared persistence on Google Drive, Python and filesystem access, and the existing runs. The default identity was still the one configured for another agent;
- with a sandbox exception authorized by the user, AWA read the shared Vault, published an `environment.profile_published` event for the CLI that passed `validate-event`, ran `compact`, and the new profile appeared in `env-list`; the personal configuration and the source repository were left unchanged.

Sandbox limits verified in the CLI session (standard mode): no access to the filesystem outside the workspace and its scratch folder, to the personal AWA configuration or to the Google Drive Vault, and no network access from the shell. Access to the Vault worked only through a one-off sandbox exception approved by the user. For AWA this means: Vault access in the CLI is `NOT_YET_GRANTED` until the user approves it, and a grant counts for that session only (see [environment-capabilities.md](../references/environment-capabilities.md)).

Reported in the CLI's inventory: Python, SQLite, Git, PowerShell, Node.js, npm, subagents, web search, Markdown artifacts and MCP servers; no browser subagent. Python, SQLite and the shell were exercised with AWA; the rest only reported, and installed tools may still be blocked by the sandbox.

So on the Windows system tested, one global installation serves Antigravity Desktop, IDE and CLI. Not yet verified: installing AWA from scratch with the CLI, and updating it from a remote source.

## Install as a native plugin (Antigravity Desktop, IDE and CLI)

Verified on Windows 11 by copying the folder. Desktop, IDE and CLI read the same global plugins folder, so one installation serves all three. Antigravity loads global plugins from `~/.gemini/config/plugins/` (on Windows `%USERPROFILE%\.gemini\config\plugins\`); Google's documentation also names a workspace folder, `.agents/plugins/`. Other operating systems are documented by Google but not tested with AWA.

1. Get the plugin folder `plugins/ai-work-architect/` from this repository (clone it, or download and extract the repository).
2. If an older AWA is installed as a skill, migrate first (next section), so that two copies are never active together.
3. Copy the whole folder, not only `SKILL.md`, to `%USERPROFILE%\.gemini\config\plugins\ai-work-architect\`. It must contain `.antigravity-plugin/plugin.json`, `assets/` and `skills/ai-work-architect/`.
4. Restart Antigravity and open Plugins → Installed: AI Work Architect must appear with the expected version.
5. Check that the `/ai-work-architect` command is offered.
6. In a new conversation, invoke the skill and ask it to check the Vault: `status` must show the expected Vault, and `environment_id` must name this environment. If the shared configuration belongs to another agent, use `--environment-id` (see [persistence.md](../references/persistence.md)).

To let the Antigravity agent do it, give it a request such as:

> Install AI Work Architect as a native Antigravity plugin from `<path of the repository>\plugins\ai-work-architect`. First list every existing AWA installation (skills and plugins folders) and tell me for each one whether it is a normal folder, a symbolic link or a junction, and its target. Follow the migration procedure in `environments/antigravity.md`; do not delete any link target, the Vault or `~/.ai-work-architect`. Ask me before removing or moving anything. Then verify the plugin, its version and the command, and run `status` with the CLI.

## Migrate from a skill installation

Older AWA versions were installed as a skill, for example in `%USERPROFILE%\.gemini\config\skills\ai-work-architect\`, sometimes as a link to a Google Drive folder. A guided procedure is enough: it runs once, and every removal needs a person to confirm it. The Vault and the configuration in `~/.ai-work-architect` are never inside these folders and are not touched.

1. Find every copy, and record what each one is:

   ```text
   Get-ChildItem "$env:USERPROFILE\.gemini\config\skills", "$env:USERPROFILE\.gemini\config\plugins" -ErrorAction SilentlyContinue | Where-Object Name -like "*work-architect*" | Select-Object FullName, LinkType, Target
   ```

   `LinkType` `SymbolicLink` or `Junction` means a link: note its `Target`, which must be kept. An empty `LinkType` means a normal folder. Also check the `.agents` folder of the workspaces you use, and the skills list in the app.
2. Take the old copy out of use without destroying anything:
   - a link: remove only the link with `cmd /c rmdir "<link path>"`. Never use `Remove-Item -Recurse` or `rmdir /s` on a link: they can delete the files in its target;
   - a normal folder: move it outside every skills folder, for example `Move-Item "<folder>" "$env:USERPROFILE\awa-skill-backup"`.
3. Install the plugin (previous section) and verify it.
4. Only after the plugin works, delete the backup folder if it is no longer wanted. A removed link needs no further step: its target is still there.

Rollback: remove the plugin folder (check first that it is a normal folder), then restore the old copy: move the backup back, or recreate the link with `cmd /c mklink /J "<link path>" "<target>"` (a junction) or `New-Item -ItemType SymbolicLink -Path "<link path>" -Target "<target>"`, which may need administrator rights or Developer Mode.

## Update

Google documents automatic updates only for plugins installed from the Antigravity Marketplace, which does not list AWA. For a copied folder, updating is manual and repeatable:

1. get the new version of this repository (`git pull` in your clone, or a new download);
2. replace the content of `%USERPROFILE%\.gemini\config\plugins\ai-work-architect\` with the new `plugins/ai-work-architect/`;
3. restart Antigravity and check the version in Plugins → Installed.

Not verified with AWA: installing or updating from GitHub with `agy plugin install https://github.com/<owner>/<repo>`. Google's documentation shows that form but not a sub-folder, branch or tag, and AWA's plugin is in a sub-folder of this repository. No `agy plugin update` command is documented, and the documentation names no third-party marketplaces.

## Antigravity CLI

On Windows, tell apart a missing CLI from one that is only missing from the PATH:

```text
where.exe agy
Test-Path "$env:USERPROFILE\.gemini\bin\agy.exe"
& "$env:USERPROFILE\.gemini\bin\agy.exe" plugin list --json
```

These are PowerShell commands; in a Command Prompt use `where agy` and `"%USERPROFILE%\.gemini\bin\agy.exe" plugin list --json`. If `where` finds nothing but the file exists, the CLI is installed and can be run with its full path (inside Antigravity IDE, the `ANTIGRAVITY_AGENTAPI_EXE` variable was also seen pointing to it), or its folder can be added to the PATH. If the file does not exist, the CLI is not installed. These paths come from one Windows installation and may differ elsewhere.

Where `agy` is available, Google documents `agy plugin validate --strict <folder>`, `agy plugin install <folder>` and `agy plugin list --json`. From a clone of this repository:

```text
agy plugin validate --strict ./plugins/ai-work-architect
agy plugin install ./plugins/ai-work-architect
agy plugin list --json
```

`agy plugin list --json` is verified with AWA; `validate` and `install` are not yet tested.

In an interactive `agy` session, invoke the skill with its qualified name, plugin then skill: `/ai-work-architect:ai-work-architect`. Desktop and IDE showed the command `/ai-work-architect`. If AWA needs the Vault outside the workspace, the CLI sandbox may block it: ask the user before approving an exception, and record events under the CLI's own identity, for example `--environment-id antigravity-cli`.

## Working with AWA

Preferred adapter, with verified Python and access to the Vault folder:

```text
python scripts/awa_cli.py ...
```

Recommended mapping when verified:

- local filesystem / PowerShell -> local execution and Vault access;
- Python -> deterministic compute and AWA CLI/cache;
- Google Drive for Desktop -> shared Vault filesystem adapter;
- subagents -> `PARALLEL` or `ISOLATE` execution;
- Markdown artifacts -> Project Brief / Handoff Pack presentation.

If the Vault sits outside the active workspace and direct editing is restricted, use the AWA Python CLI via command execution rather than writing event JSON manually. If the AWA configuration on the device was created by another agent, record events under Antigravity's own identity with `--environment-id` instead of creating a temporary configuration. In Antigravity IDE and CLI, `status` may suggest `antigravity-ide` or `antigravity-cli` from host variables (`host_hint`); confirm it before using it.

## 0.8.0 Native Orchestrator Coexistence and Capability Notes

- **Planner / Executor separation**: When Antigravity Orchestrator handles planning-execution handoffs and subagent tracking natively, do not build duplicate AWA orchestrator loops or duplicate task checklists. Use AWA for logical decomposition, microtask aggregation before subagent calls, minimal-context contracts, verification gates, `STEP_RECONCILED` accounting, and Vault learning.
- **Model & effort control**: Only claim differentiated model or reasoning effort selection when the runtime explicitly exposes and verifies it; otherwise classify subagent configuration as `INHERITED` or `UNAVAILABLE`.
- **Read-only checks & sandbox safety**: Run `python scripts/awa_cli.py --read-only --vault <path> query-context` inside read-only contexts without triggering SQLite creation. Sandbox exceptions remain `AVAILABLE_WITH_APPROVAL` until granted by the user.
