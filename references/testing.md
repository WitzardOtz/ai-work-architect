# Testing protocol

[English](testing.md) | [Italiano](../docs/it/references/testing.md)

After installation, test the environment rather than only reviewing the Skill.

Minimum checks:

1. initialize local/shared profile;
2. publish environment profile;
3. open run;
4. `pending` finds it;
5. recommendation/execution events are written;
6. `close-latest` closes it;
7. `compact` generates indexes;
8. delete local cache and `rebuild-cache`; reconstructed state must match;
9. two distinct environments can write different immutable events to the same shared Vault;
10. query-context returns compact evidence, not the whole Vault;
11. `validate-event` accepts an event file written by each environment, and both environments report the same SHA-256 for it;
12. after `retract` on a test event, `env-list`, `pending` and `compact` no longer show it and the original file is unchanged;
13. two environments on one device, sharing one configuration and Vault, record events under their own identity with `--environment-id` or `AWA_ENVIRONMENT_ID`, and the configuration file is unchanged;
14. knowledge reuse (L4a): `python tests/l4a_test.py` records five lessons on an isolated Vault and retrieves them from another identity through `query-context`, the indexes and a simulated reader without CLI, including a retraction and a cache rebuild. It never touches a real Vault.

Real validation should include:

- simple task that must not be over-architected;
- hybrid deterministic-compute -> LLM task;
- long project requiring decomposition/handoff.

Prefer 5–10 real runs before redesigning the architecture again, unless a blocking bug appears.

## Package self-check

Before publishing a change, run `python tests/package_check.py` from the skill folder. It checks the skill frontmatter, local Markdown links, paired English/Italian coverage, version consistency across code, manifest and documentation, and the absence of private paths. It verifies structure only. It also checks that `schemas/event.schema.json` matches the event types and outcomes in the code.

## Optional improvement experiments

When evaluating an AWA change, follow [controlled-improvement.md](controlled-improvement.md). Fix criteria and budget before execution, compare a preserved baseline and candidate, and use separate validation cases. Recheck a composed candidate. Existing runtime tests and the skill validator verify structure/runtime compatibility; they do not establish that routing, decomposition or user outcomes improved. Record behavioral efficacy as not tested until an actual comparison supports it.
