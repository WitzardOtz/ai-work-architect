# Logging and learning

[English](logging-learning.md) | [Italiano](../docs/it/references/logging-learning.md)

## Observability

A substantive AWA invocation should create a compact persistent run trace when canonical storage is reachable.

The event Vault is the evidence base. Aggregate registries are derived views.

## Recommendation vs actual

Always preserve the distinction between:

- what AWA recommended ex ante;
- what was actually executed;
- any user/environment override.

## Run outcomes

- FIRST_PASS_ACCEPTED
- MINOR_CORRECTION
- MAJOR_CORRECTION
- REROUTED
- FAILED
- ABANDONED
- OUTCOME_UNKNOWN

A run with `run.started` and no `run.closed` is projected as `PENDING`.

## Failure classes

Useful categories include factual, reasoning, coverage, instruction, context, tool, format, hallucination, style, efficiency, architecture and routing.

## Recording observations

Run events alone do not populate the resource registry. When a closed run gives usable evidence about a model, tool, Skill, execution pattern or the environment itself, record it as a separate observation and query it later:

```text
python scripts/awa_cli.py observe-capability --resource-id <model-or-tool> --task-family <family> --capability <capability> --assessment <STRONG|ADEQUATE|WEAK> --confidence <LOW|MEDIUM|HIGH> --evidence-type <run|comparison|documentation>
python scripts/awa_cli.py observe-skill --skill-id <skill> --version <version> --outcome <outcome>
python scripts/awa_cli.py observe-pattern --pattern-id <pattern> --version <version> --outcome <outcome>
python scripts/awa_cli.py query-context --task-family <family> --capability <capability>
```

All three observation commands also take `--notes`, `--metrics` (JSON), `--applies-when` and `--environment-key`.

The current CLI stores `assessment`, `confidence`, `evidence-type` and `outcome` as free text; the values shown are a suggested vocabulary, not an enforced one. Use the resource's exact identifier, preferably its `id` in the public resource registry (see [resource-registry.md](resource-registry.md)), put effort and context strategy in `--configuration` (JSON), and keep notes compact and free of sensitive content. Each observation carries its environment and date; read both before reusing it.

## Consolidating lessons at the end of a run

Before `run-close`, ask one question: did this run teach something another run, or another environment, should know? Record each lesson where a later reader will look for it:

| Lesson | Where |
|---|---|
| a capability or restriction verified for the environment | environment profile (`probe --extra`), with `status` and `evidence` (see [environment-capabilities.md](environment-capabilities.md)) |
| a restriction met in this session only | `observe-pattern` with `scope: session` in the notes |
| an attempt that failed | `observe-pattern --outcome FAILED`, plus `--failure-mode` on the run |
| a solution, a workaround or an alternative path | `observe-pattern --outcome VALIDATED`, one pattern per solution |
| model or tool performance | `observe-capability` |

Use a stable, descriptive `--pattern-id` (for example `vault-outside-workspace`) so later observations of the same lesson line up. Write the notes in this form, leaving out the keys that do not apply:

```text
applies_when: <conditions>; scope: session|environment|device; observed: <what happened>; solution: <what worked>; avoid: <what not to do>; evidence: <run id, event id, output, date>
```

`query-context` and the indexes return these keys parsed in `lesson`, with the raw `notes`. `--applies-when` stores the conditions as a separate field and takes precedence over the notes.

Keep the scope honest: a restriction seen in one session (a sandbox prompt, a missing grant) is not a property of the environment until it is verified again in another session; a property of the device (an installed tool, a folder) is not a property of every environment on it.

**Attribution.** The event header always names who recorded the observation. `--environment-key` names the environment the observation is about, when different (for example, a lesson about Codex recorded from Antigravity). Without it, the observation applies to the recording environment, as before.

**When writing is not allowed** (a test prompt that forbids it, a read-only connector, a sandbox without a grant): do not lose the lessons. End the report with a "Lessons to record" list, one item per lesson with pattern id, outcome, conditions, scope and evidence, ready to be recorded later with the user's consent. Never record them silently afterwards.

## Reading lessons back

`query-context --task-family <family>` returns, besides runs and environment profiles:

- `resource_observations`: capability observations with `configuration`, `metrics`, `notes`, `applies_when`, `lesson`, `source_event_id` and `recorded_by`;
- `pattern_observations` and `skill_observations`: with `outcome`, `applies_when`, `lesson`, `notes`, `metrics`, `source_event_id` and `recorded_by`;
- runs with their `failure_mode` and `notes`.

`--environment-key <key>` keeps only observations about that environment; `--current-environment-only` keeps those about the current one. Retracted observations never appear. `compact` writes the same lessons to `index/patterns.json` for readers without the CLI (see [cloud-adapters.md](cloud-adapters.md)).

## Learning governance

```text
observation -> repeated pattern -> policy candidate -> policy update
```

Do not alter default routing from one isolated run. Preserve evidence provenance, environment and date.

## Controlled comparisons

For requested experiments or recurring problems, use [controlled-improvement.md](controlled-improvement.md). Link baseline/candidate versions, comparison evidence, decision scope and rollback reference through existing run events. Experiment decisions (`ADOPT`, `REVISE`, `REJECT`, `KEEP_BASE`) are payload metadata, not new run outcomes. Keep structural checks, behavioral evidence and user acceptance distinct. Findings remain scoped observations until repeated evidence supports broader use.

## Token discipline

Logging itself should be deterministic and compact. The model should never reread full logs merely to continue a task. Use compact indexes / targeted queries.
