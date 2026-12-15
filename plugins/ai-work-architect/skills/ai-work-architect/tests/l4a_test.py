#!/usr/bin/env python3
"""L4a: reuse of operational knowledge across environments, on an isolated Vault.

Stdlib only. Never touches a real Vault: everything runs in a temporary folder.

One environment records five synthetic lessons (a restriction, a failure, a
solution, an alternative and an applicability condition), one of them about a
different environment than the writer. A second identity must retrieve them
through `query-context`, through the indexes written by `compact`, and through
a simulated cloud reader that has no CLI: it reads `index/patterns.json`,
applies retractions from the canonical events, adds lessons newer than the
index, and falls back to the canonical events when the index is missing. One
lesson is then retracted and must disappear from every path, also after
`rebuild-cache`.

Prints one line per check (PASS/FAIL) and exits 1 if any check fails. Checks on
real clients (a connector-only agent such as Dot) are reported as NOT TESTED.
"""
from __future__ import annotations

import json
import re
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, str(ROOT / "scripts" / "awa_cli.py")]
FAMILY = "vault-maintenance"
WRITER = "codex-desktop"
OTHER_WRITER = "antigravity-cli"
READER = "claude-code"
DEVICE = "PC-L4A"
CODEX_KEY = f"{DEVICE}__{WRITER}"


# ---------- simulated connector-only reader (no CLI, no cache) ----------
def normalize_family(value):
    """Task families are stored lowercase with spaces and hyphens turned into '_'."""
    return re.sub(r"_+", "_", re.sub(r"[\s\-]+", "_", str(value).strip().lower())) if value else value

def _events(vault: Path):
    for path in sorted((vault / "events").rglob("*.json")):
        if path.name.startswith(".tmp-"):
            continue
        try:
            yield json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            continue


def _lesson_from_event(event: dict) -> dict:
    payload = event.get("payload") or {}
    kind = "pattern" if event["event_type"] == "pattern.observed" else "skill"
    return {"kind": kind, f"{kind}_id": payload.get(f"{kind}_id"), "outcome": payload.get("outcome"),
            "environment_key": payload.get("environment_key"), "task_family": payload.get("task_family"),
            "applies_when": payload.get("applies_when"), "notes": payload.get("notes"),
            "metrics": payload.get("metrics") or {}, "source_event_id": event["event_id"],
            "recorded_by": {"environment": event.get("environment"), "device_id": event.get("device_id")}}


def cloud_read_lessons(vault: Path, task_family=None, environment_key=None):
    """The procedure in references/cloud-adapters.md, as a connector-only agent would follow it."""
    events = list(_events(vault))
    retracted = {(e.get("payload") or {}).get("target_event_id") for e in events if e["event_type"] == "event.retracted"}
    index = vault / "index" / "patterns.json"
    manifest = vault / "index" / "manifest.json"
    if index.is_file():
        lessons = json.loads(index.read_text(encoding="utf-8"))
        generated = json.loads(manifest.read_text(encoding="utf-8")).get("generated_at", "") if manifest.is_file() else ""
        known = {item["source_event_id"] for item in lessons}
        newer = [e for e in events if e["event_type"] in ("pattern.observed", "skill.observed")
                 and e["occurred_at"] > generated and e["event_id"] not in known]
        lessons = lessons + [_lesson_from_event(e) for e in newer]
        source = "index"
    else:
        lessons = [_lesson_from_event(e) for e in events if e["event_type"] in ("pattern.observed", "skill.observed")]
        source = "events"
    lessons = [item for item in lessons if item["source_event_id"] not in retracted]
    if task_family:
        lessons = [item for item in lessons if item.get("task_family") == normalize_family(task_family)]
    if environment_key:
        lessons = [item for item in lessons if (item.get("environment_key") or "").lower() == environment_key.lower()]
    return source, lessons


# ---------- harness ----------
class Matrix:
    def __init__(self):
        self.rows = []

    def check(self, name, ok, detail=""):
        self.rows.append(("PASS" if ok else "FAIL", name, detail))

    def note(self, status, name, detail):
        self.rows.append((status, name, detail))

    @property
    def failed(self):
        return [r for r in self.rows if r[0] == "FAIL"]


def run_l4a(verbose: bool = True) -> Matrix:
    m = Matrix()
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        vault = base / "vault"
        cfg = base / "config.json"
        cfg.write_text(json.dumps({"schema_version": "0.4", "mode": "SHARED_GOOGLE_DRIVE", "vault_root": str(vault),
                                   "device_id": DEVICE, "environment_id": WRITER, "cache_db": str(base / "cache.db"),
                                   "shared_provider": "GOOGLE_DRIVE"}), encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if not k.startswith(("AWA_", "ANTIGRAVITY_", "DATA_CLOUD_"))}
        env["AWA_CONFIG_PATH"] = str(cfg)

        def cli(args, identity=None, expect=0):
            full = CLI + (["--environment-id", identity] if identity else []) + args
            p = subprocess.run(full, capture_output=True, text=True, env=env)
            if p.returncode != expect:
                raise AssertionError(f"{args}: exit {p.returncode}: {p.stderr.strip()}")
            return json.loads(p.stdout) if p.stdout.strip() else None

        # 1. Five lessons, written by Codex except one written by the Antigravity CLI about Codex.
        lessons = [
            ("vault-outside-workspace", "RESTRICTED", WRITER, None,
             "scope: session; observed: the sandbox blocked the Vault folder outside the workspace; "
             "solution: ask the user for a one-off sandbox exception; evidence: run R_TEST, 2026-12-10"),
            ("direct-json-write", "FAILED", WRITER, None,
             "observed: writing event JSON by hand produced an invalid ULID; avoid: hand-written events; "
             "evidence: validate-event output, 2026-12-10"),
            ("cli-probe-with-override", "VALIDATED", WRITER, None,
             "solution: run the CLI with --environment-id codex-desktop; evidence: env-list shows the profile"),
            ("connector-upload-alternative", "VALIDATED", OTHER_WRITER, CODEX_KEY,
             "observed: when the CLI cannot reach the Vault, a Drive connector can upload the event; "
             "solution: validate-event before upload, read back and compare SHA-256; evidence: hashes matched"),
            ("shared-config-identity", "VALIDATED", WRITER, None,
             "observed: the shared configuration carries another agent's identity; "
             "solution: pass --environment-id; evidence: regression test identity_checks"),
        ]
        written = {}
        for pid, outcome, writer, key, notes in lessons:
            args = ["observe-pattern", "--pattern-id", pid, "--version", "0.7.1", "--task-family", FAMILY,
                    "--outcome", outcome, "--notes", notes, "--metrics", json.dumps({"attempts": 1})]
            if key:
                args += ["--environment-key", key]
            if pid == "shared-config-identity":
                args += ["--applies-when", "several agents share one AWA configuration on one device"]
            written[pid] = cli(args, writer)
        skill = cli(["observe-skill", "--skill-id", "ai-work-architect", "--version", "0.7.1", "--task-family", FAMILY,
                     "--outcome", "FIRST_PASS_ACCEPTED", "--notes", "applies_when: Vault reachable; evidence: L4a"], WRITER)
        unrelated = cli(["observe-pattern", "--pattern-id", "unrelated", "--version", "1", "--task-family", "research",
                         "--outcome", "VALIDATED", "--notes", "observed: other family"], READER)
        m.check("five lessons and one skill observation written", len(written) == 5 and skill and unrelated)

        # 2. A second identity retrieves them with query-context.
        ctx = cli(["query-context", "--task-family", FAMILY, "--limit", "20"], READER)
        pats = {p["pattern_id"]: p for p in ctx["pattern_observations"]}
        m.check("query-context returns the five lessons", set(pats) == {l[0] for l in lessons}, str(sorted(pats)))
        m.check("task-family filter excludes other families", "unrelated" not in pats)
        cross = pats.get("connector-upload-alternative", {})
        m.check("attribution: lesson about codex recorded by antigravity-cli",
                cross.get("environment_key") == CODEX_KEY and cross.get("recorded_by", {}).get("environment") == OTHER_WRITER)
        m.check("default environment_key is the writer's when omitted",
                pats.get("direct-json-write", {}).get("environment_key") == CODEX_KEY
                and pats["direct-json-write"]["recorded_by"]["environment"] == WRITER)
        m.check("outcomes kept", {p: pats[p]["outcome"] for p in pats} == {l[0]: l[1] for l in lessons})
        m.check("applicability: structured and from notes",
                pats["shared-config-identity"]["applies_when"].startswith("several agents")
                and pats["vault-outside-workspace"]["lesson"].get("scope") == "session")
        m.check("evidence, notes, metrics and source_event_id kept",
                all(p["lesson"].get("evidence") and p["notes"] and p["metrics"] == {"attempts": 1}
                    and p["source_event_id"] == written[p["pattern_id"]]["event_id"] for p in pats.values()))
        m.check("skill observations retrievable", [s["skill_id"] for s in ctx["skill_observations"]] == ["ai-work-architect"]
                and ctx["skill_observations"][0]["applies_when"] == "Vault reachable")
        by_env = cli(["query-context", "--task-family", FAMILY, "--environment-key", CODEX_KEY, "--limit", "20"], READER)
        m.check("environment filter by the environment the lesson applies to",
                {p["pattern_id"] for p in by_env["pattern_observations"]} == set(pats))
        none = cli(["query-context", "--task-family", FAMILY, "--current-environment-only", "--limit", "20"], READER)
        m.check("current-environment filter: nothing applies to the reader", none["pattern_observations"] == [])

        # 3. Indexes from compact.
        cli(["compact"], READER)
        index = json.loads((vault / "index" / "patterns.json").read_text(encoding="utf-8"))
        idx_pats = {i["pattern_id"] for i in index if i["kind"] == "pattern" and i["task_family"] == normalize_family(FAMILY)}
        m.check("index/patterns.json holds the five lessons and the skill",
                idx_pats == set(pats) and any(i["kind"] == "skill" for i in index))
        m.check("index entries keep attribution and evidence",
                all(i.get("source_event_id") and i.get("recorded_by") and "lesson" in i for i in index))
        manifest = json.loads((vault / "index" / "manifest.json").read_text(encoding="utf-8"))
        m.check("manifest lists patterns.json", "patterns.json" in manifest.get("indexes", []))

        # 4. Cloud reader: index path and canonical fallback.
        source, cloud = cloud_read_lessons(vault, FAMILY)
        m.check("cloud reader from the index", source == "index" and {l.get("pattern_id") for l in cloud if l["kind"] == "pattern"} == set(pats))
        no_index = base / "copy-without-index"
        shutil.copytree(vault, no_index)
        shutil.rmtree(no_index / "index")
        source, cloud = cloud_read_lessons(no_index, FAMILY)
        m.check("cloud reader falls back to canonical events", source == "events"
                and {l.get("pattern_id") for l in cloud if l["kind"] == "pattern"} == set(pats))
        late = cli(["observe-pattern", "--pattern-id", "late-lesson", "--version", "0.7.1", "--task-family", FAMILY,
                    "--outcome", "VALIDATED", "--notes", "observed: written after compact"], WRITER)
        source, cloud = cloud_read_lessons(vault, FAMILY)
        m.check("cloud reader adds lessons newer than the index", any(l.get("source_event_id") == late["event_id"] for l in cloud))

        # 5. Retraction: one lesson disappears from every path, before and after compact and rebuild.
        target = written["direct-json-write"]["event_id"]
        cli(["retract", target, "--reason", "L4a retraction check"], READER)
        _, stale_index_read = cloud_read_lessons(vault, FAMILY)
        m.check("cloud reader drops a retracted lesson even from a stale index",
                all(l["source_event_id"] != target for l in stale_index_read))
        after = cli(["query-context", "--task-family", FAMILY, "--limit", "20"], READER)
        m.check("retracted lesson absent from query-context",
                "direct-json-write" not in {p["pattern_id"] for p in after["pattern_observations"]})
        cli(["compact"], READER)
        index = json.loads((vault / "index" / "patterns.json").read_text(encoding="utf-8"))
        m.check("retracted lesson absent from regenerated index", all(i["source_event_id"] != target for i in index))
        shutil.rmtree(no_index)
        shutil.copytree(vault, no_index)
        shutil.rmtree(no_index / "index")
        _, fallback = cloud_read_lessons(no_index, FAMILY)
        m.check("retracted lesson absent from canonical fallback", all(l["source_event_id"] != target for l in fallback))
        before_rebuild = cli(["query-context", "--task-family", FAMILY, "--limit", "20"], READER)
        cli(["rebuild-cache"], READER)
        after_rebuild = cli(["query-context", "--task-family", FAMILY, "--limit", "20"], READER)
        keys = ("pattern_observations", "skill_observations", "resource_observations", "relevant_runs")
        m.check("query-context identical after rebuild-cache",
                all(before_rebuild[k] == after_rebuild[k] for k in keys))
        cli(["compact"], READER)
        rebuilt_index = json.loads((vault / "index" / "patterns.json").read_text(encoding="utf-8"))
        m.check("index identical after rebuild-cache", rebuilt_index == index)
        source_index, from_index = cloud_read_lessons(vault, FAMILY)
        source_events, from_events = cloud_read_lessons(_fresh_copy(vault, base), FAMILY)
        m.check("index path and canonical fallback agree",
                source_index == "index" and source_events == "events"
                and sorted(l["source_event_id"] for l in from_index) == sorted(l["source_event_id"] for l in from_events))
        api = {p["source_event_id"] for p in after_rebuild["pattern_observations"] + after_rebuild["skill_observations"]}
        m.check("cloud reader and query-context agree", {l["source_event_id"] for l in from_index} == api)
        m.check("configuration file unchanged", json.loads(cfg.read_text(encoding="utf-8"))["environment_id"] == WRITER)

        # 6. Recurring validated strategy (e.g. Dot daily digest) and its retraction.
        strat_notes = (
            "applies_when: daily sources unchanged; scope: environment; "
            "observed: pipeline Python dedup + digest succeeded; solution: check manifest + current month then run; "
            "avoid: full discovery on ordinary runs; evidence: run R_STRAT_1"
        )
        strat = cli(["observe-pattern", "--pattern-id", "strategy.daily_news", "--version", "1",
                     "--task-family", "daily_press_digest", "--outcome", "VALIDATED",
                     "--notes", strat_notes,
                     "--metrics", json.dumps({"reusable_strategy": True, "validated_runs_count": 3})], WRITER)
        ro_ctx = cli(["--read-only", "query-context", "--task-family", "daily_press_digest", "--query", "strategy.daily_news"], READER)
        m.check("read-only query-context retrieves recurring strategy",
                any(x["pattern_id"] == "strategy.daily_news" and x["metrics"].get("reusable_strategy") for x in ro_ctx["environment_lessons"]))
        cli(["compact"], READER)
        _, cloud_strat = cloud_read_lessons(vault, "daily_press_digest")
        m.check("cloud reader retrieves recurring strategy from index",
                any(x.get("pattern_id") == "strategy.daily_news" for x in cloud_strat))
        cli(["retract", strat["event_id"], "--reason", "strategy revoked in L4a check"], READER)
        ro_after = cli(["--read-only", "query-context", "--task-family", "daily_press_digest", "--query", "strategy.daily_news"], READER)
        _, cloud_after = cloud_read_lessons(vault, "daily_press_digest")
        m.check("revoked recurring strategy removed from read-only and cloud reader",
                all(x.get("pattern_id") != "strategy.daily_news" for x in ro_after["environment_lessons"])
                and all(x.get("pattern_id") != "strategy.daily_news" for x in cloud_after))

    m.note("NOT TESTED", "connector-only reader on a real client (e.g. Dot via Google Drive)",
           "simulated by cloud_read_lessons; L4b needs explicit authorization")
    m.note("NOT TESTED", "CLI on a real host other than this test runner", "run tests/l4a_test.py there")
    if verbose:
        for status, name, detail in m.rows:
            print(f"{status:10} {name}" + (f"  [{detail}]" if detail and status != "PASS" else ""))
    return m


def _fresh_copy(vault: Path, base: Path) -> Path:
    copy = base / "copy-fresh"
    if copy.exists():
        shutil.rmtree(copy)
    shutil.copytree(vault, copy)
    shutil.rmtree(copy / "index")
    return copy


def main() -> None:
    m = run_l4a()
    if m.failed:
        raise SystemExit(1)
    print("AWA L4a knowledge reuse: PASS (automated checks)")


if __name__ == "__main__":
    main()
