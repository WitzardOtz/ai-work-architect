# AWA: practical guide

[English](USER_GUIDE_EN.md) | [Italiano](USER_GUIDE_IT.md)

AWA helps an AI agent organize work: clarify the outcome, split it into verifiable tasks, choose available and permitted resources, check results, and preserve continuity in project files.

It is a skill with instructions, templates and supporting tools. The wizard is a conversation with the agent using the skill, not a separate application with its own screens. Actual capabilities depend on the environment, tools and permissions.

## 1. Install and start

Pick one row and one version. Choose **Stable** for everyday use or **Preview** if you were invited to test RC4. The links below point to the exact versions shown.

| Where will you use AWA? | Stable | Preview |
|---|---|---|
| ChatGPT / Dot · Claude | [Download 0.7.1](https://github.com/WitzardOtz/ai-work-architect/releases/download/v0.7.1/ai-work-architect-skill.zip) | [Download 0.8.0-rc4](https://github.com/WitzardOtz/ai-work-architect/releases/download/v0.8.0-rc4/ai-work-architect-skill.zip) |
| Codex | [Download 0.7.1](https://github.com/WitzardOtz/ai-work-architect/releases/download/v0.7.1/ai-work-architect-codex-plugin.zip) | [Download 0.8.0-rc4](https://github.com/WitzardOtz/ai-work-architect/releases/download/v0.8.0-rc4/ai-work-architect-codex-plugin.zip) |
| Antigravity · Windows | Plugin folder · [0.7.1](https://github.com/WitzardOtz/ai-work-architect/archive/refs/tags/v0.7.1.zip) | Plugin folder · [0.8.0-rc4](https://github.com/WitzardOtz/ai-work-architect/archive/refs/tags/v0.8.0-rc4.zip) |

### ChatGPT and Dot

1. Download `ai-work-architect-skill.zip` and keep it zipped.
2. In ChatGPT open **Plugins → Skills → Add → Upload from your computer**, choose the ZIP and wait for the scan. Confirm installation if prompted.
3. Look for **AI Work Architect** or `ai-work-architect` among installed skills. If you use Dot, check that it is available there too. Availability can vary by product, plan and workspace permissions.
4. If **Skills** is missing or uploads are disabled, check your account and ask your administrator about permissions. Attaching the file to a chat does not install it. [OpenAI guide](https://help.openai.com/en/articles/20001066-skills-in-chatgpt)

### Claude

Open **Plugins → Add → Upload plugin** and upload `ai-work-architect-skill.zip` without extracting it. If your interface shows **Customize**, choose **Skills → + → Create skill → Upload a skill**. Check for AWA among enabled plugins or skills. [Claude guide](https://support.claude.com/en/articles/12512180-use-skills-in-claude)

### Codex

For the version you chose, use `ai-work-architect-codex-plugin.zip`. In **Customize → Plugins → Add**, select the ZIP upload option. Check the version in the plugin details.

Alternatively, choose **Add plugin marketplace**, enter `WitzardOtz/ai-work-architect` and install **AI Work Architect**. The Git reference `main` tracks development and can include a preview. For a specific version use the ZIP in the table.

### Antigravity on Windows

1. If you already have a skill or plugin copy, follow the [migration guide](environments/antigravity.md) first. Keep only one active copy.
2. Extract the archive in the table. Open the extracted folder, then `plugins`. Copy the `ai-work-architect` folder into `%USERPROFILE%\.gemini\config\plugins\`.
3. Check for `%USERPROFILE%\.gemini\config\plugins\ai-work-architect\.antigravity-plugin\plugin.json`. Restart the app and open **Plugins → Installed** or **Customizations → Installed**. Check that AWA is enabled. The IDE and CLI may share the global installation.

### Claude Code and other agents

For Claude Code run `claude plugin marketplace add WitzardOtz/ai-work-architect`, then `claude plugin install ai-work-architect@witzardotz`. Native verification is still pending. See `claude plugin --help` for updates. If your agent reads skill folders, extract the skill ZIP into its skills directory. Check for `.../skills/ai-work-architect/SKILL.md` and keep the subfolders.

### First run

Select AWA in the app if possible and send this message.

> Use AI Work Architect. Read the version from SKILL.md and tell me what it is. If you cannot verify it, say so. Help me plan a 30-minute meeting to decide the budget for our next event. Leave memory unconfigured for now.

Compare the file or manifest version with your chosen column. A well-organized response alone does not establish activation. If the previous version appears, check for duplicate active copies. To update a manual installation, use the ZIP for your chosen release and the app's update process. If you can only see the skill name and cannot access the file, the version is unverified.

### Optional memory

You can start with the skill alone. To reuse lessons across tasks, ask the agent to guide you through local or shared memory setup. Google Drive is optional. The agent should report any access limitations. Set up a company profile separately.

## 2. If you are the first person configuring the company

Say:

> Let's configure AWA for my company. Help me connect our existing documents and prepare context that colleagues can reuse.

AWA guides you through:

1. Identifying the organization and scope: the whole company, a team or a specific project.
2. Choosing a private profile location and the documents or links to consult. You can start without documents, explicitly leaving information to be verified.
3. Separating background context, procedures, mandatory policies and preferences. Extracted rules retain source references; assumptions do not become approved policies.
4. Reviewing inspected sources, missing access, rules, conflicts and unknown information.
5. Confirming which profile to use within the chosen scope and saving a private reference for resuming work.

The result may include a compact profile, a source index and a pointer from the project. Original documents remain in place; AWA retrieves only relevant material. Colleague reuse requires a shared reference reachable by recipients: a local path on your PC is insufficient.

### The message for colleagues

After the first reusable setup, AWA automatically prepares a message to copy to colleagues. It includes the actual profile reference, scope and instruction to connect it without rebuilding it. If the shared reference is missing, the message remains a draft and AWA explains what to complete. It neither sends the message nor grants access automatically.

Illustrative example, to complete with actual details:

> We have configured our company context for AWA. Install the skill if needed, then ask: "Connect the existing company profile at [shared link] for [company and scope]. Verify my access and the current version, show the applicable rules, and ask only for missing details about my role and project. Reuse the configured context."

## 3. If a colleague has already configured the company

Use their message and profile link. AWA checks your access, environment and version, clarifies your scope, and fills only missing details. The shared company profile is reused; your role, access and project binding remain separate from the first configurator's.

| Level | Contents |
|---|---|
| Company | Sources, policies, procedures, terminology and common preferences |
| User and environment | Role, actual access and available tools |
| Project | Objective, applicable constraints, plan, checkpoint and log |

Sharing a profile does not give everyone the same permissions. If a source is unreachable, AWA reports the limitation. It does not automatically copy the whole archive or the colleague's authorizations.

## 4. During work

AWA applies relevant constraints before selecting tools, environments and data paths. For example, when a confirmed rule prohibits sending confidential documents to external services, an external tool's technical availability does not make it usable for those documents.

For work spanning sessions, AWA keeps short tasks, a plan, checkpoint and log in project files. The checkpoint records completed/open work, changed files, decisions, checks actually run and their results, and the next concrete action. Start with [project-work.md](templates/project-work.md).

On resumption it checks the profile reference and version. If relevant changes or stale sources appear, it clarifies their effect before the affected action. This is an agent check during work; there is no service automatically notifying every user.

You can ask to update policies, switch organizations or return to personal mode. Disconnecting a profile does not automatically delete company documents or previous records.

## 5. Data locations and limitations

The public repository contains only the skill, instructions and generic templates. Filled company profiles, documents, personal configuration, events and caches remain outside the public package. The Vault is the compact execution record, not a copy of the company knowledge base.

The AI host must be authorized to process the material before it is opened. The profile guides the agent but does not replace permissions, network controls or infrastructure protection and does not certify compliance. Profile bindings are agent-managed: `awa_cli.py` manages the Vault but does not automatically load or enforce company policies.

Structure, references and publication have been verified. The company workflow still needs validation through real onboarding; improved decision efficacy has not been established. The [improvement protocol](references/controlled-improvement.md) supports evidence-based comparisons of variants.

## References

- [First-use setup](references/first-run-setup.md)
- [Company wizard and colleague instructions](references/organization-context-setup.md)
- [Company profile template](templates/organization-profile.md)
- [Source index](templates/organization-sources.md)
- [Changelog](CHANGELOG.md)
- [Apache License 2.0: English explanation](docs/LICENSE_EN.md), covering the AWA package rather than your private documents
