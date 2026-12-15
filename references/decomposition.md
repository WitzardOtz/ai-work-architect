# Work Decomposition and Aggregation Rules

[English](decomposition.md) | [Italiano](../docs/it/references/decomposition.md)

## Logical Decomposition vs Execution Grouping

Decompose to understand; aggregate to execute efficiently.

1. Identify the final deliverable and essential acceptance criteria first.
2. Break the goal into logical steps (`step_id` within `plan_id`) wherever dependencies, verification boundaries, or genuinely different transformations require clarity.
3. **Do not** multiply execution calls or subagent delegations just because logical items can be enumerated.

## Task Granularity Rule

One task is the smallest unit that stably preserves:

- one clear objective;
- identifiable inputs;
- one dominant transformation;
- an evaluable output;
- explicit verification criteria.

Do **not** create separate tasks only because:

- tools change inside the same deliverable;
- data is split into many homogeneous items;
- two consecutive transformations can run safely in one deterministic script.

## Pre-Execution Aggregation Criteria

Before launching model calls or workers on multiple items:

- **Eliminate**: drop steps or records that do not change the deliverable.
- **Deduplicate**: collapse identical or equivalent items before running LLM inference; propagate verified labels carefully afterward.
- **Deterministic substitution**: use Python, SQL, regex, or CLI transforms whenever exact or structural rules solve the step.
- **Merge (`N:1_merged`)**: combine homogeneous microtasks sharing rules and context into one batch or single consolidated call when fixed coordination overhead exceeds per-item ambiguity.
- **Separate exceptions**: route routine homogeneous cases to deterministic code or lower-cost batch processing, isolate ambiguous edge cases for a higher-capability reviewer or coordinator, and sample-check routine outputs against systematic batch error.
- **Split (`1:N_split`)**: divide execution only when context size, throughput, independence of judgment, or risk isolation genuinely justifies separate runs.

## Dependencies and Gates

Tag links explicitly:

- `requires`
- `feeds`
- `validates`
- `revises`

Place deterministic or editorial verification gates before downstream steps propagate early mistakes or systematic batch errors.

## Skill Extraction Test

Trigger a skill decision (`NO` / `MAYBE` / `YES`) on:

- repetition across runs;
- strict consistency requirements;
- long-term reuse across sessions or environments;
- error consequence;

rather than difficulty alone.
