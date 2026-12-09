# Antigravity environment profile

[English](antigravity.md) | [Italiano](../docs/it/environments/antigravity.md)

Last reviewed: 2026-12-09. Evidence: one installation and Vault test in Antigravity Desktop on Windows 11 (9 December 2026), and Google's plugin documentation. Re-verify after product changes.

Antigravity can run locally or as a remote agent in the cloud. Identify which before routing: a remote agent has no local filesystem, PowerShell or locally synced Vault unless verified, and is a cloud environment for AWA.

## Capabilities observed (Windows 11 desktop, 2026-12-09)

Tested directly:

- AWA 0.7.0 loaded as a native plugin, with its version, logo and the `/ai-work-architect` command shown in the app;
- shell commands through PowerShell, Python 3.14 and SQLite: the AWA CLI read an existing shared Vault and wrote one event that passed `validate-event`;
- local filesystem and a Google Drive for Desktop folder holding the Vault.

Reported in the environment inventory, not tested with AWA: Git, subagents, a browser subagent, web search, image generation, artifacts and MCP servers.

Not available in that test: the Antigravity CLI (`agy`) was not on the PATH. The desktop installation below does not need it.

## Install as a native plugin (Antigravity Desktop)

Verified on Windows 11. Antigravity loads global plugins from `~/.gemini/config/plugins/` (on Windows `%USERPROFILE%\.gemini\config\plugins\`); Google's documentation also names a workspace folder, `.agents/plugins/`. Other operating systems are documented by Google but not tested with AWA.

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

Where `agy` is available, Google documents `agy plugin validate --strict <folder>`, `agy plugin install <folder>` and `agy plugin list --json`. From a clone of this repository:

```text
agy plugin validate --strict ./plugins/ai-work-architect
agy plugin install ./plugins/ai-work-architect
agy plugin list --json
```

These commands are not yet tested with AWA.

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

If the Vault sits outside the active workspace and direct editing is restricted, use the AWA Python CLI via command execution rather than writing event JSON manually. If the AWA configuration on the device was created by another agent, record events under Antigravity's own identity with `--environment-id` instead of creating a temporary configuration.
