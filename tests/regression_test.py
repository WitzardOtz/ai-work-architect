#!/usr/bin/env python3
from __future__ import annotations
import json
import os
import subprocess
import tempfile
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
from awa_vault import AWAConfig, AWAVault, VERSION, new_ulid  # noqa


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def main():
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        vault = base / "shared" / "AWA"

        cfg_a = AWAConfig("SHARED_GOOGLE_DRIVE", str(vault), "PC-A", "antigravity-local", base/"a.json", str(base/"a.db"), "GOOGLE_DRIVE")
        cfg_b = AWAConfig("SHARED_GOOGLE_DRIVE", str(vault), "PC-B", "claude-cowork", base/"b.json", str(base/"b.db"), "GOOGLE_DRIVE")
        cfg_a.save(); cfg_b.save()

        a = AWAVault(cfg_a)
        b = AWAVault(cfg_b)
        try:
            a.publish_environment_profile({"python":{"status":"AVAILABLE"}, "subagents":{"status":"AVAILABLE"}})
            b.publish_environment_profile({"python":{"status":"AVAILABLE"}, "drive_connector":{"status":"AVAILABLE"}})
            r = a.start_run(project_id="P2", task_family="research", description="Cross-environment run")
            b.scan_new_events()
            check(len(b.pending(project_id="P2")) == 1, "second environment sees run")
            b.close_latest(project_id="P2", outcome="MINOR_CORRECTION", notes="closed in another environment")
            a.scan_new_events()
            check(a.pending(project_id="P2") == [], "first environment sees close")

            envs = a.environment_profiles()
            keys = {e["environment_key"] for e in envs}
            check("PC-A__antigravity-local" in keys and "PC-B__claude-cowork" in keys, "local availability profiles stay separate")

            # Duplicate event_id in a different file must not duplicate semantic state.
            event = a.write_event("capability.observed", task_family="research", summary="dup test", payload={
                "observation_id":"OBS1","resource_id":"model-x","environment_key":cfg_a.environment_key,
                "task_family":"research","capability":"reasoning","assessment":"STRONG","confidence":"MEDIUM",
                "evidence_type":"real_task","configuration":{},"metrics":{},"observed_at":"2026-09-26T00:00:00Z"
            })
            original = next(vault.rglob(f"{event['event_id']}__*.json"))
            dup = original.parent / f"DUPLICATE__{original.name}"
            dup.write_bytes(original.read_bytes())
            before = a.conn.execute("SELECT COUNT(*) FROM events WHERE event_id=?", (event["event_id"],)).fetchone()[0]
            a.scan_new_events()
            after = a.conn.execute("SELECT COUNT(*) FROM events WHERE event_id=?", (event["event_id"],)).fetchone()[0]
            check(before == 1 and after == 1, "event_id dedupe")

            # Readers ignore temp files.
            tmp = vault / "events" / "2026" / "09" / ".tmp-bad.json"
            tmp.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text("{broken", encoding="utf-8")
            a.scan_new_events()

            # Invalid close outcome rejected.
            failed = False
            try:
                a.close_run(r["run_id"], outcome="GREAT")
            except ValueError:
                failed = True
            check(failed, "invalid outcome")

            # Rewriting mutable configuration and indexes must work on Windows too.
            cfg_a.save()
            check(json.loads(cfg_a.config_path.read_text(encoding="utf-8"))["device_id"] == "PC-A", "config replacement")
            a.compact()
            event_bytes = {p: p.read_bytes() for p in vault.rglob("*.json") if "events" in p.parts}
            later = a.start_run(project_id="INDEX-REFRESH", task_family="setup-verification", description="Second compaction includes new pending run")
            a.compact()
            pending_index = json.loads((vault / "index" / "pending.json").read_text(encoding="utf-8"))
            check(any(row["run_id"] == later["run_id"] for row in pending_index), "index replacement reflects new run")
            a.close_run(later["run_id"], outcome="OUTCOME_UNKNOWN")
            a.compact()
            pending_index = json.loads((vault / "index" / "pending.json").read_text(encoding="utf-8"))
            check(not any(row["run_id"] == later["run_id"] for row in pending_index), "index replacement reflects close")
            check(all(p.read_bytes() == raw for p, raw in event_bytes.items()), "compaction leaves immutable event files unchanged")

            # New identifiers are filename-safe.
            check(new_ulid().isalnum(), "ULID safe")
        finally:
            a.close(); b.close()

    # Projection must not depend on the order in which event files arrive.
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        vault = base / "vault"
        src = AWAVault(AWAConfig(mode="LOCAL", vault_root=str(vault), device_id="PC-O", environment_id="order-test",
                                 config_path=base / "src.json", cache_db=str(base / "src.db")))
        try:
            src.publish_environment_profile({"python": {"status": "UNKNOWN"}}, last_verified="2026-01-01T00:00:00Z")
            src.publish_environment_profile({"python": {"status": "AVAILABLE"}}, last_verified="2026-02-01T00:00:00Z")
            r = src.start_run(project_id="ORDER", task_family="setup-verification", description="Order independence")
            src.recommend(r["run_id"], {"plan": "a"})
            src.record_execution(r["run_id"], {"tool": "x"})
            src.close_run(r["run_id"], outcome="MINOR_CORRECTION", notes="n")
            still_open = src.start_run(project_id="ORDER", task_family="setup-verification", description="Still open")
            expected = [dict(row) for row in src.conn.execute("SELECT * FROM run_state ORDER BY run_id")]
        finally:
            src.close()
        paths = sorted((vault / "events").rglob("*.json"))
        for label, ordering in (("reverse", list(reversed(paths))), ("closed-first", sorted(paths, key=lambda p: "run.closed" not in p.name))):
            other = AWAVault(AWAConfig(mode="LOCAL", vault_root=str(vault), device_id="PC-O", environment_id="order-test",
                                       config_path=base / f"{label}.json", cache_db=str(base / f"{label}.db")))
            try:
                other.conn.execute("DELETE FROM seen_files"); other.conn.commit()
                for path in ordering:
                    other._ingest_file(path)
                got = [dict(row) for row in other.conn.execute("SELECT * FROM run_state ORDER BY run_id")]
                check(got == expected, f"run state independent of arrival order ({label})")
                check([p["run_id"] for p in other.pending(project_id="ORDER")] == [still_open["run_id"]], f"pending after {label} ingestion")
                profile = other.environment_profiles()[0]
                check(profile["capabilities"]["python"]["status"] == "AVAILABLE", f"latest environment profile wins ({label})")
            finally:
                other.close()

    # CLI reports user errors as one line with exit code 2, never a traceback.
    cli = [sys.executable, str(SCRIPTS / "awa_cli.py")]
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        env = dict(os.environ, AWA_CONFIG_PATH=str(base / "missing" / "config.json"))
        p = subprocess.run(cli + ["status"], capture_output=True, text=True, env=env)
        check(p.returncode == 2 and "Traceback" not in p.stderr and "not initialized" in p.stderr, "uninitialized CLI error")
        p = subprocess.run(cli + ["--version"], capture_output=True, text=True, env=env)
        check(p.returncode == 0 and VERSION in p.stdout, "CLI version")
        cfg = AWAConfig(mode="LOCAL", vault_root=str(base / "vault"), device_id="PC-C", environment_id="cli-test",
                        config_path=base / "config.json", cache_db=str(base / "cache.db"))
        cfg.save()
        with_cfg = cli + ["--config", str(cfg.config_path)]
        p = subprocess.run(with_cfg + ["run-close", "R_NONE", "--outcome", "GREAT"], capture_output=True, text=True, env=env)
        check(p.returncode == 2 and "Traceback" not in p.stderr and "invalid outcome" in p.stderr, "invalid outcome CLI error")
        p = subprocess.run(with_cfg + ["probe", "--extra", "{broken"], capture_output=True, text=True, env=env)
        check(p.returncode == 2 and "Traceback" not in p.stderr and "invalid JSON" in p.stderr, "invalid JSON CLI error")
        events = list((base / "vault").rglob("events/**/*.json")) if (base / "vault").exists() else []
        check(events == [], "rejected CLI commands write no events")

    retraction_checks()
    validation_checks()
    identity_checks()
    probe_checks()
    knowledge_checks()
    readonly_and_late_sync_checks()
    readonly_anomaly_and_retraction_checks()
    readonly_retraction_alignment_checks()
    cross_cutting_and_evaluative_checks()
    reroute_projection_checks()
    from reconciliation_test import run_cli_end_to_end_reconciliation_check, run_rc3_anomaly_a_and_b_checks, run_reconciliation_checks
    run_reconciliation_checks()
    run_cli_end_to_end_reconciliation_check()
    run_rc3_anomaly_a_and_b_checks()
    print(f"AWA v{VERSION} regression test: PASS")


def projection_snapshot(v):
    return {
        "runs": [dict(r) for r in v.conn.execute("SELECT * FROM run_state ORDER BY run_id")],
        "profiles": [dict(r) for r in v.conn.execute("SELECT * FROM environment_profiles ORDER BY environment_key")],
        "observations": [dict(r) for r in v.conn.execute("SELECT * FROM resource_observations ORDER BY observation_id")],
        "retractions": [dict(r) for r in v.conn.execute("SELECT * FROM retractions ORDER BY target_event_id")],
    }


def retraction_checks():
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        vault = base / "vault"
        cfg = AWAConfig(mode="LOCAL", vault_root=str(vault), device_id="PC-R", environment_id="real-env",
                        config_path=base / "r.json", cache_db=str(base / "r.db"))
        v = AWAVault(cfg)
        try:
            v.publish_environment_profile({"python": {"status": "AVAILABLE"}})
            # A test profile written by another writer, as a cloud agent would.
            fake = v.write_event("environment.profile_published", environment="synthetic-test", device_id="synthetic",
                                 summary="interop test", payload={"environment_key": "synthetic__synthetic-test",
                                                                  "capabilities": {}})
            kept = v.start_run(project_id="RET", task_family="research", description="Run that stays")
            v.close_run(kept["run_id"], outcome="FIRST_PASS_ACCEPTED")
            reopened = v.start_run(project_id="RET", task_family="research", description="Close recorded by mistake")
            wrong_close = v.close_run(reopened["run_id"], outcome="FAILED")
            gone = v.start_run(project_id="RET", task_family="research", description="Test run")
            obs = v.observe_capability(resource_id="model-x", task_family="research", capability="reasoning",
                                       assessment="STRONG", confidence="LOW", evidence_type="test")
            files_before = {p: p.read_bytes() for p in (vault / "events").rglob("*.json")}

            check(len(v.environment_profiles()) == 2, "test profile visible before retraction")
            for target in (fake["event_id"], wrong_close["event_id"], gone["event_id"], obs["event_id"]):
                result = v.retract(target, reason="interoperability test, not real evidence")
                check(result["already_retracted"] is False, "retraction written")
            keys = {e["environment_key"] for e in v.environment_profiles()}
            check(keys == {"PC-R__real-env"}, "retracted profile leaves every view")
            states = {r["run_id"]: r for r in (dict(x) for x in v.conn.execute("SELECT * FROM run_state"))}
            check(states[kept["run_id"]]["status"] == "CLOSED", "untouched run keeps its state")
            check(states[reopened["run_id"]]["status"] == "OPEN", "retracted close reopens the run")
            check(gone["run_id"] not in states, "retracted run.started removes the run")
            check(v.query_context(task_family="research")["resource_observations"] == [], "retracted observation hidden")
            check(all(p.read_bytes() == raw for p, raw in files_before.items()), "retraction never changes original files")
            check(v.status()["retracted"] == 4 and len(v.retractions()) == 4, "retractions listed")
            check(v.retract(fake["event_id"], reason="again")["already_retracted"] is True, "retraction is idempotent")
            for bad, message in (((v.retractions()[0]["retraction_event_id"],), "retracting a retraction"),
                                 (("01ABCDEFGHJKMNPQRSTVWXYZ00",), "retracting an unknown event")):
                try:
                    v.retract(*bad, reason="x")
                    check(False, f"{message} must fail")
                except ValueError:
                    pass
            try:
                v.retract(obs["event_id"], reason="  ")
                check(False, "empty reason must fail")
            except ValueError:
                pass
            expected = projection_snapshot(v)
            v.compact()
            check(not any(e["environment_key"].startswith("synthetic") for e in
                          json.loads((vault / "index" / "environments.json").read_text(encoding="utf-8"))),
                  "compact index excludes retracted profile")
        finally:
            v.close()

        # Same result whatever the arrival order, including retractions before their targets.
        paths = sorted((vault / "events").rglob("*.json"))
        retraction_first = sorted(paths, key=lambda p: "event.retracted" not in p.name)
        for label, ordering in (("reverse", list(reversed(paths))), ("retractions-first", retraction_first)):
            other = AWAVault(AWAConfig(mode="LOCAL", vault_root=str(vault), device_id="PC-R", environment_id="real-env",
                                       config_path=base / f"{label}.json", cache_db=str(base / f"{label}.db")))
            try:
                other.conn.execute("DELETE FROM seen_files"); other.conn.commit()
                for path in ordering:
                    other._ingest_file(path)
                check(projection_snapshot(other) == expected, f"retractions independent of arrival order ({label})")
                other.rebuild_cache()
                check(projection_snapshot(other) == expected, f"rebuild reproduces retractions ({label})")
            finally:
                other.close()


def knowledge_checks():
    """Observations are readable back with their provenance; L4a runs on an isolated Vault."""
    from awa_vault import parse_lesson_notes
    parsed = parse_lesson_notes("applies_when: Vault outside workspace; scope: session; observed: blocked; a; b; "
                                "solution: ask for an exception; avoid: hand edits; evidence: run R_1")
    check(parsed == {"applies_when": "Vault outside workspace", "scope": "session", "observed": "blocked; a; b",
                     "solution": "ask for an exception", "avoid": "hand edits", "evidence": "run R_1"},
          f"note convention parsed, ';' kept inside values: {parsed}")
    check(parse_lesson_notes("free text without keys") == {} and parse_lesson_notes(None) == {}, "free notes tolerated")
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        v = AWAVault(AWAConfig(mode="LOCAL", vault_root=str(base / "vault"), device_id="PC-K", environment_id="writer",
                               config_path=base / "k.json", cache_db=str(base / "k.db")))
        try:
            v.observe_capability(resource_id="m", task_family="research", capability="c", assessment="ok",
                                 confidence="LOW", evidence_type="test", configuration={"effort": "low"},
                                 metrics={"n": 1}, notes="observed: fine")
            old_style = v.write_event("pattern.observed", task_family="research", payload={
                "observation_id": "PO_OLD", "pattern_id": "old", "version": "1", "environment_key": "PC-K__writer",
                "task_family": "research", "outcome": "VALIDATED", "metrics": {}, "notes": None,
                "observed_at": "2026-11-01T00:00:00Z"})
            ctx = v.query_context(task_family="research")
            cap = ctx["resource_observations"][0]
            legacy_keys = {"resource_id", "environment_key", "task_family", "capability", "assessment", "confidence",
                           "evidence_type", "observed_at"}
            check(legacy_keys <= set(cap) and cap["configuration"] == {"effort": "low"} and cap["metrics"] == {"n": 1}
                  and cap["notes"] == "observed: fine" and cap["source_event_id"], "capability observations complete and compatible")
            old = ctx["pattern_observations"][0]
            check(old["pattern_id"] == "old" and old["applies_when"] is None and old["lesson"] == {}
                  and old["source_event_id"] == old_style["event_id"], "observations written before 0.7.1 readable")
            v.compact()
            view = json.loads((base / "vault" / "index" / "capability-view.json").read_text(encoding="utf-8"))
            check(legacy_keys <= set(view[0]) and view[0]["notes"] == "observed: fine", "capability-view keeps old fields, adds notes")
        finally:
            v.close()
    sys.path.insert(0, str(ROOT / "tests"))
    from l4a_test import run_l4a
    matrix = run_l4a(verbose=False)
    check(not matrix.failed, f"L4a: {matrix.failed}")


def probe_checks():
    """A tool is reported AVAILABLE only when it ran in this session."""
    import awa_vault
    from unittest import mock
    caps = awa_vault.detect_local_capabilities()
    check(caps["python"]["status"] == "AVAILABLE" and caps["python"]["evidence"] == "tested", "python probed")
    check(caps["shell"]["status"] == "AVAILABLE" and caps["shell"]["evidence"] == "tested", "shell probed really")
    with mock.patch.object(awa_vault.shutil, "which", return_value=None):
        down = awa_vault.detect_local_capabilities()
        check(down["git"] == {"status": "UNAVAILABLE", "evidence": "not_found"}, "missing tool")
        check(down["shell"] == {"status": "UNAVAILABLE", "evidence": "not_found"}, "missing shell is unavailable")
    with mock.patch.object(awa_vault.shutil, "which", return_value="/usr/bin/tool"), \
         mock.patch.object(awa_vault.subprocess, "run", side_effect=PermissionError("sandbox")):
        blocked = awa_vault.detect_local_capabilities()
        check(blocked["git"]["status"] == "UNAVAILABLE" and blocked["git"]["evidence"] == "installed_not_runnable", "installed but blocked is not available")
        check(blocked["shell"]["status"] == "UNAVAILABLE" and blocked["shell"]["evidence"] == "installed_not_runnable", "blocked shell is unavailable")
    failed = subprocess.CompletedProcess(["tool"], 1, "", "denied")
    with mock.patch.object(awa_vault.shutil, "which", return_value="/usr/bin/tool"), \
         mock.patch.object(awa_vault.subprocess, "run", return_value=failed):
        down2 = awa_vault.detect_local_capabilities()
        check(down2["git"]["status"] == "UNAVAILABLE", "failing tool is not available")
        check(down2["shell"]["status"] == "UNAVAILABLE", "failing shell is not available")


def readonly_and_late_sync_checks():
    """--read-only touches zero files/dirs/SQLite/WAL and handles missing cache and late-arriving synced events."""
    cli = [sys.executable, str(SCRIPTS / "awa_cli.py")]
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        vault = base / "vault"
        cfg = AWAConfig(mode="LOCAL", vault_root=str(vault), device_id="PC-RO", environment_id="writer",
                        config_path=base / "cfg.json", cache_db=str(base / "writer.db"))
        cfg.save()
        v = AWAVault(cfg)
        try:
            r1 = v.start_run(project_id="RO", task_family="research", description="Indexed run")
            v.close_run(r1["run_id"], outcome="FIRST_PASS_ACCEPTED")
            v.compact()
            # Simulate a late-arriving synced event from another device with occurred_at BEFORE manifest.generated_at
            # and a newer retraction, without running compact().
            manifest = json.loads((vault / "index" / "manifest.json").read_text(encoding="utf-8"))
            late_id = new_ulid()
            late_ev = {
                "schema_version": "1.0",
                "event_id": late_id,
                "occurred_at": "2020-01-01T00:00:00Z",
                "event_type": "pattern.observed",
                "architect_version": VERSION,
                "environment": "other-env",
                "device_id": "PC-RO",
                "run_id": None,
                "project_id": None,
                "task_family": "late_family",
                "summary": "late synced lesson",
                "payload": {
                    "observation_id": "PO_LATE",
                    "pattern_id": "late-sync-pattern",
                    "version": "1",
                    "environment_key": "PC-RO__writer",
                    "task_family": "late_family",
                    "outcome": "VALIDATED",
                    "notes": "observed: arrived late via sync",
                },
            }
            late_path = vault / "events" / "2020" / "01" / f"{late_id}__pattern.observed__no-run__no-project__other-env.json"
            late_path.parent.mkdir(parents=True, exist_ok=True)
            late_path.write_text(json.dumps(late_ev), encoding="utf-8")

            r_retract = v.observe_pattern(pattern_id="to-retract", version="1", task_family="research", outcome="VALIDATED", notes="temp")
            v.retract(r_retract["event_id"], reason="late retraction check")
        finally:
            v.close()

        # Copy vault WITHOUT any cache/config and snapshot every file & mtime_ns.
        iso_vault = base / "isolated_ro_vault"
        import shutil
        shutil.copytree(vault, iso_vault)
        snapshot_before = {p.relative_to(iso_vault).as_posix(): (p.stat().st_size, p.stat().st_mtime_ns)
                           for p in sorted(iso_vault.rglob("*")) if p.is_file()}
        empty_cfg_dir = base / "no_config_dir"
        env = dict(os.environ, AWA_CONFIG_PATH=str(empty_cfg_dir / "config.json"))

        # 1. --read-only --vault works WITHOUT config.json and catches late-arriving synced events (COMPLETE).
        p = subprocess.run(cli + ["--read-only", "--vault", str(iso_vault), "--environment-id", "writer", "--device-id", "PC-RO",
                                  "query-context", "--task-family", "late_family"],
                           capture_output=True, text=True, env=env)
        check(p.returncode == 0, f"read-only query-context failed: {p.stderr}")
        out = json.loads(p.stdout)
        check(out["_read_meta"]["read_only"] is True and out["_read_meta"]["sqlite_touched"] is False, "read-only meta")
        check(out["_read_meta"]["completeness"] == "COMPLETE", f"expected COMPLETE: {out['_read_meta']}")
        check(out["_read_meta"]["late_events_detected"] >= 1, f"late event detected: {out['_read_meta']}")
        check(any(x["pattern_id"] == "late-sync-pattern" for x in out["pattern_observations"]), "late-arriving synced event projected")
        check(all(x["pattern_id"] != "to-retract" for x in out["environment_lessons"]), "retracted lesson excluded")

        # 2. --index-only marks PARTIAL_INDEX_ONLY.
        p_idx = subprocess.run(cli + ["--read-only", "--index-only", "--vault", str(iso_vault), "status"],
                               capture_output=True, text=True, env=env)
        check(p_idx.returncode == 0 and json.loads(p_idx.stdout)["_read_meta"]["completeness"] == "PARTIAL_INDEX_ONLY",
              "index-only reports PARTIAL_INDEX_ONLY")

        # 3. Write commands in --read-only fail cleanly with exit 2.
        p_wr = subprocess.run(cli + ["--read-only", "--vault", str(iso_vault), "compact"], capture_output=True, text=True, env=env)
        check(p_wr.returncode == 2 and "Traceback" not in p_wr.stderr, "write rejected in read-only mode")

        # 4. Zero files, dirs, SQLite, WAL or config created/modified.
        check(not empty_cfg_dir.exists(), "no config dir created in read-only")
        snapshot_after = {p.relative_to(iso_vault).as_posix(): (p.stat().st_size, p.stat().st_mtime_ns)
                          for p in sorted(iso_vault.rglob("*")) if p.is_file()}
        check(snapshot_before == snapshot_after, "isolated vault completely untouched after --read-only commands")


def readonly_anomaly_and_retraction_checks():
    """Verify Criticità B (§3.5): all 9 isolated ReadOnlyVaultReader scenarios without writes."""
    from awa_vault import ReadOnlyVaultReader
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        valid_ev = {
            "schema_version": "1.0", "event_id": "01JZZZZ0000000000000009501",
            "occurred_at": "2026-12-13T08:00:00Z", "event_type": "pattern.observed",
            "architect_version": "0.8.0", "environment": "codex-desktop", "device_id": "PC-B",
            "run_id": None, "project_id": "DAILY", "task_family": "news_digest",
            "summary": "active recurring strategy",
            "payload": {
                "observation_id": "PO_STRAT1", "pattern_id": "strategy.daily_news", "version": "1",
                "environment_key": "PC-B__codex-desktop", "task_family": "news_digest",
                "outcome": "VALIDATED", "metrics": {"reusable_strategy": True},
                "notes": "applies_when: daily briefing; scope: environment",
            },
        }
        future_ev = {
            "schema_version": "1.0", "event_id": "01JZZZZ0000000000000009502",
            "occurred_at": "2026-12-13T08:05:00Z", "event_type": "future.telemetry_snapshot",
            "architect_version": "0.9.0", "environment": "codex-desktop", "device_id": "PC-B",
            "run_id": None, "project_id": None, "task_family": None, "summary": "future", "payload": {"k": 1},
        }

        def make_ev_dir(sub: str) -> Path:
            d = base / sub / "events" / "2026" / "12"
            d.mkdir(parents=True, exist_ok=True)
            (d / "01JZZZZ0000000000000009501__pattern.observed__no-run__DAILY__codex-desktop.json").write_text(json.dumps(valid_ev), encoding="utf-8")
            return base / sub

        # 1. Clean valid vault -> COMPLETE with local scope.
        v1 = make_ev_dir("v1_valid")
        (v1 / "events" / "2026" / "12" / ".tmp-partial.json").write_text("{", encoding="utf-8")
        ro1 = ReadOnlyVaultReader(vault_root=v1, device_id="PC-B", environment_id="codex-desktop")
        m1 = ro1.status()["_read_meta"]
        check(m1["completeness"] == "COMPLETE" and m1["completeness_scope"] == "local_vault_events_only"
              and m1["retractions_verifiable"] is True and m1["fast_path_safe"] is True and m1["temp_files_ignored"] == 1,
              f"case 1 clean valid vault failed: {m1}")

        # 2. Unreadable/corrupt JSON event -> PARTIAL_UNREADABLE_EVENTS & retractions_verifiable False.
        v2 = make_ev_dir("v2_corrupt")
        (v2 / "events" / "2026" / "12" / "01JZZZZ0000000000000009599__pattern.observed__no-run__no-project__x.json").write_text("{bad json", encoding="utf-8")
        ro2 = ReadOnlyVaultReader(vault_root=v2, device_id="PC-B", environment_id="codex-desktop")
        m2 = ro2.status()["_read_meta"]
        check(m2["completeness"] == "PARTIAL_UNREADABLE_EVENTS" and m2["anomalies"] == {"invalid_json": 1}
              and m2["retractions_verifiable"] is False and m2["fast_path_safe"] is False and m2["usable_events"] == 1,
              f"case 2 corrupt json failed: {m2}")

        # 3. Missing required fields -> PARTIAL_INVALID_EVENTS.
        v3 = make_ev_dir("v3_missing")
        (v3 / "events" / "2026" / "12" / "01JZZZZ0000000000000009598__pattern.observed__no-run__no-project__x.json").write_text(json.dumps({"hello": 1}), encoding="utf-8")
        ro3 = ReadOnlyVaultReader(vault_root=v3, device_id="PC-B", environment_id="codex-desktop")
        m3 = ro3.status()["_read_meta"]
        check(m3["completeness"] == "PARTIAL_INVALID_EVENTS" and m3["anomalies"] == {"missing_required_fields": 1}
              and m3["retractions_verifiable"] is False and m3["usable_events"] == 1,
              f"case 3 missing fields failed: {m3}")

        # 4 & 5. Mixed anomalies + corrupt suspected retraction file + future event + valid strategy still queryable but flagged!
        v4 = make_ev_dir("v4_mixed_retract")
        (v4 / "events" / "2026" / "12" / "01JZZZZ0000000000000009502__future.telemetry_snapshot__no-run__no-project__codex-desktop.json").write_text(json.dumps(future_ev), encoding="utf-8")
        (v4 / "events" / "2026" / "12" / "01JZZZZ0000000000000009597__event.retracted__no-run__no-project__codex-desktop.json").write_text("{corrupt retract", encoding="utf-8")
        (v4 / "events" / "2026" / "12" / "01JZZZZ0000000000000009596__pattern.observed__no-run__no-project__codex-desktop.json").write_text(json.dumps({"payload": "not_a_dict", "event_id": "X", "event_type": "pattern.observed", "occurred_at": "2026-12-13T08:10:00Z", "schema_version": "1.0"}), encoding="utf-8")
        snap4_before = {p.relative_to(v4).as_posix(): (p.stat().st_size, p.stat().st_mtime_ns) for p in sorted(v4.rglob("*")) if p.is_file()}
        ro4 = ReadOnlyVaultReader(vault_root=v4, device_id="PC-B", environment_id="codex-desktop")
        ctx4 = ro4.query_context(query="strategy.daily_news")
        m4 = ctx4["_read_meta"]
        check(m4["completeness"] == "PARTIAL_MIXED_ANOMALIES" and m4["usable_events"] == 2 and m4["ignored_events"] == 2
              and m4["unknown_event_types"] == 1 and m4["suspected_retraction_files_affected"] == 1 and m4["retractions_verifiable"] is False,
              f"case 4/5 mixed + retraction anomaly failed: {m4}")
        strat_lessons = [x for x in ctx4["environment_lessons"] if x.get("pattern_id") == "strategy.daily_news"]
        check(len(strat_lessons) == 1 and strat_lessons[0]["requires_current_verification"] is True
              and strat_lessons[0].get("retraction_verification_status") == "UNVERIFIABLE_DUE_TO_READ_ANOMALY",
              f"valid strategy kept queryable but flagged unverifiable: {strat_lessons}")
        # Case 9: zero filesystem/SQLite writes even under errors!
        snap4_after = {p.relative_to(v4).as_posix(): (p.stat().st_size, p.stat().st_mtime_ns) for p in sorted(v4.rglob("*")) if p.is_file()}
        check(snap4_before == snap4_after and not (v4 / "cache").exists(), "case 9 zero writes under errors")

        # 7. Conflicting duplicate event_id with different content vs identical Drive copy.
        v7 = make_ev_dir("v7_conflicting_dup")
        (v7 / "events" / "2026" / "12" / "01JZZZZ0000000000000009501__b_copy_identical.json").write_text(json.dumps(valid_ev), encoding="utf-8")
        diff_ev = dict(valid_ev, summary="MODIFIED CONTENT")
        (v7 / "events" / "2026" / "12" / "01JZZZZ0000000000000009501__z_copy_conflicting.json").write_text(json.dumps(diff_ev), encoding="utf-8")
        ro7 = ReadOnlyVaultReader(vault_root=v7, device_id="PC-B", environment_id="codex-desktop")
        m7 = ro7.status()["_read_meta"]
        check(m7["completeness"] == "PARTIAL_CONFLICTING_DUPLICATES" and m7["anomalies"] == {"conflicting_duplicate_id": 1}
              and m7["retractions_verifiable"] is False,
              f"case 7 conflicting duplicate failed: {m7}")

        # 8. Index-only + corrupt index handling.
        v8 = base / "v8_corrupt_index"
        (v8 / "index").mkdir(parents=True)
        (v8 / "index" / "manifest.json").write_text(json.dumps({"generated_at": "2026-12-13T09:00:00Z"}), encoding="utf-8")
        (v8 / "index" / "patterns.json").write_text("{corrupt index", encoding="utf-8")
        ro8 = ReadOnlyVaultReader(vault_root=v8, device_id="PC-B", environment_id="codex-desktop", index_only=True)
        m8 = ro8.status()["_read_meta"]
        check(m8["completeness"] == "PARTIAL_CORRUPT_INDEX" and m8["anomalies"].get("corrupt_index", 0) >= 1
              and m8["retractions_verifiable"] is False,
              f"case 8 corrupt index failed: {m8}")


def readonly_retraction_alignment_checks():
    """Verify Anomaly C (§4.3): all 9 retraction validation vs ReadOnlyVaultReader parity cases."""
    from awa_vault import ReadOnlyVaultReader, validate_event

    def mk_strat(eid: str) -> dict:
        return {
            "schema_version": "1.0", "event_id": eid, "occurred_at": "2026-12-13T08:00:00Z",
            "event_type": "pattern.observed", "architect_version": "0.8.0", "environment": "codex-desktop",
            "device_id": "PC-C", "run_id": None, "project_id": "DAILY", "task_family": "news_digest",
            "summary": "active recurring strategy",
            "payload": {
                "observation_id": f"PO_{eid}", "pattern_id": "strategy.daily_news", "version": "1",
                "environment_key": "PC-C__codex-desktop", "task_family": "news_digest", "outcome": "VALIDATED",
                "metrics": {"reusable_strategy": True}, "notes": "applies_when: daily; scope: environment",
            },
        }

    def mk_ret(eid: str, target: str | None, reason: str = "revoked") -> dict:
        pl = {"reason": reason}
        if target is not None:
            pl["target_event_id"] = target
        return {
            "schema_version": "1.0", "event_id": eid, "occurred_at": "2026-12-13T09:00:00Z",
            "event_type": "event.retracted", "architect_version": "0.8.0", "environment": "codex-desktop",
            "device_id": "PC-C", "run_id": None, "project_id": None, "task_family": None,
            "summary": "retraction", "payload": pl,
        }

    strat_id = "01JZZZZ0000000000000009801"
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)

        # 1. Valid retraction excludes strategy & remains COMPLETE / verifiable.
        v1 = base / "c1_valid_ret" / "events" / "2026" / "12"
        v1.mkdir(parents=True)
        r1 = mk_ret("01JZZZZ0000000000000009802", strat_id)
        check(validate_event(r1) == [], "C1 valid retraction passes validator")
        (v1 / f"{strat_id}__pattern.observed__no-run__DAILY__codex-desktop.json").write_text(json.dumps(mk_strat(strat_id)), encoding="utf-8")
        (v1 / "01JZZZZ0000000000000009802__event.retracted__no-run__no-project__codex-desktop.json").write_text(json.dumps(r1), encoding="utf-8")
        ro1 = ReadOnlyVaultReader(vault_root=base / "c1_valid_ret", device_id="PC-C", environment_id="codex-desktop")
        ctx1 = ro1.query_context(query="strategy.daily_news")
        check(ctx1["_read_meta"]["completeness"] == "COMPLETE" and ctx1["_read_meta"]["retractions_verifiable"] is True
              and ctx1["_read_meta"]["fast_path_safe"] is True and ctx1["environment_lessons"] == [],
              f"C1 failed: {ctx1}")

        # 2, 3, 4. Invalid retractions (missing target, non-ULID target, self-retraction) match validator rejection!
        bad_cases = [
            ("c2_missing_target", mk_ret("01JZZZZ0000000000000009803", None)),
            ("c3_non_ulid_target", mk_ret("01JZZZZ0000000000000009804", "NOT_A_ULID")),
            ("c4_self_retract", mk_ret("01JZZZZ0000000000000009805", "01JZZZZ0000000000000009805")),
        ]
        for label, bad_ev in bad_cases:
            check(len(validate_event(bad_ev)) > 0, f"{label} rejected by validator")
            vdir = base / label
            edir = vdir / "events" / "2026" / "12"
            edir.mkdir(parents=True)
            (edir / f"{strat_id}__pattern.observed__no-run__DAILY__codex-desktop.json").write_text(json.dumps(mk_strat(strat_id)), encoding="utf-8")
            (edir / f"{bad_ev['event_id']}__event.retracted__no-run__no-project__codex-desktop.json").write_text(json.dumps(bad_ev), encoding="utf-8")
            snap_b = {p.relative_to(vdir).as_posix(): (p.stat().st_size, p.stat().st_mtime_ns) for p in sorted(vdir.rglob("*")) if p.is_file()}
            ro_b = ReadOnlyVaultReader(vault_root=vdir, device_id="PC-C", environment_id="codex-desktop")
            ctx_b = ro_b.query_context(query="strategy.daily_news")
            m_b = ctx_b["_read_meta"]
            check(m_b["completeness"] == "PARTIAL_INVALID_EVENTS" and m_b["retractions_verifiable"] is False
                  and m_b["fast_path_safe"] is False and m_b["anomalies"].get("invalid_retraction") == 1,
                  f"{label} read_meta mismatch: {m_b}")
            # Case 7 & 9: valid strategy remains preserved/flagged, zero writes on disk.
            check(len(ctx_b["environment_lessons"]) == 1
                  and ctx_b["environment_lessons"][0]["requires_current_verification"] is True
                  and ctx_b["environment_lessons"][0]["retraction_verification_status"] == "UNVERIFIABLE_DUE_TO_READ_ANOMALY",
                  f"{label} did not preserve/flag valid strategy: {ctx_b['environment_lessons']}")
            snap_a = {p.relative_to(vdir).as_posix(): (p.stat().st_size, p.stat().st_mtime_ns) for p in sorted(vdir.rglob("*")) if p.is_file()}
            check(snap_b == snap_a and not (vdir / "cache").exists(), f"{label} wrote to disk")

        # 5 & 6. Valid retraction arriving BEFORE unsynced target stays stored & COMPLETE; late target arrives -> immediately retracted!
        v56 = base / "c56_early_retract"
        ed56 = v56 / "events" / "2026" / "12"
        ed56.mkdir(parents=True)
        early_ret = mk_ret("01JZZZZ0000000000000009810", strat_id)
        (ed56 / "01JZZZZ0000000000000009810__event.retracted__no-run__no-project__codex-desktop.json").write_text(json.dumps(early_ret), encoding="utf-8")
        ro5 = ReadOnlyVaultReader(vault_root=v56, device_id="PC-C", environment_id="codex-desktop")
        m5 = ro5.status()["_read_meta"]
        check(m5["completeness"] == "COMPLETE" and m5["retractions_verifiable"] is True
              and len(ro5.retractions()) == 1 and ro5.retractions()[0]["target_event_id"] == strat_id,
              f"C5 valid early retraction must stay COMPLETE and stored: {m5}")
        # Case 6: target later syncs -> immediately retracted and absent from lessons.
        (ed56 / f"{strat_id}__pattern.observed__no-run__DAILY__codex-desktop.json").write_text(json.dumps(mk_strat(strat_id)), encoding="utf-8")
        ro6 = ReadOnlyVaultReader(vault_root=v56, device_id="PC-C", environment_id="codex-desktop")
        ctx6 = ro6.query_context(query="strategy.daily_news")
        check(ctx6["_read_meta"]["completeness"] == "COMPLETE" and ctx6["environment_lessons"] == [],
              f"C6 late target must be excluded: {ctx6}")

        # 8. Future unknown event_type stays COMPLETE & backward-compatible.
        v8f = base / "c8_future"
        ed8f = v8f / "events" / "2026" / "12"
        ed8f.mkdir(parents=True)
        fut = {
            "schema_version": "1.0", "event_id": "01JZZZZ0000000000000009820", "occurred_at": "2026-12-13T10:00:00Z",
            "event_type": "future.custom_signal", "architect_version": "0.9.0", "environment": "codex-desktop",
            "device_id": "PC-C", "run_id": None, "project_id": None, "task_family": None, "summary": "future", "payload": {"x": 1},
        }
        (ed8f / "01JZZZZ0000000000000009820__future.custom_signal__no-run__no-project__codex-desktop.json").write_text(json.dumps(fut), encoding="utf-8")
        ro8f = ReadOnlyVaultReader(vault_root=v8f, device_id="PC-C", environment_id="codex-desktop")
        m8f = ro8f.status()["_read_meta"]
        check(m8f["completeness"] == "COMPLETE" and m8f["unknown_event_types"] == 1 and m8f["retractions_verifiable"] is True,
              f"C8 future event failed: {m8f}")


def cross_cutting_and_evaluative_checks():
    """Verify (pattern_id, environment_key) grouping, compact alternate profiles, and evaluative run counts."""
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        cfg = AWAConfig(mode="LOCAL", vault_root=str(base / "vault"), device_id="PC-TEST", environment_id="codex-desktop",
                        config_path=base / "c.json", cache_db=str(base / "c.db"))
        cfg.save()
        v = AWAVault(cfg)
        try:
            v.publish_environment_profile({"python": {"status": "AVAILABLE"}, "shell": {"status": "AVAILABLE"}})
            v.write_event("environment.profile_published", environment="antigravity-cli", device_id="PC-TEST",
                          payload={"environment_key": "PC-TEST__antigravity-cli",
                                   "capabilities": {"python": {"status": "AVAILABLE"}, "extra_blob": {"nested": list(range(50))}}})
            # Same pattern_id in TWO different environments + conflict in the same environment buried beyond limit=5.
            v.observe_pattern(pattern_id="g-mount-access", version="1", task_family="awa_vault_maintenance",
                              outcome="RESTRICTED", environment_key="PC-TEST__codex-desktop",
                              applies_when="drive mount missing", notes="scope: session; observed: denied")
            v.observe_pattern(pattern_id="g-mount-access", version="1", task_family="codex_validation",
                              outcome="VALIDATED", environment_key="PC-TEST__codex-desktop",
                              applies_when="drive mount active", notes="scope: environment; solution: read directly")
            v.observe_pattern(pattern_id="g-mount-access", version="1", task_family="antigravity_validation",
                              outcome="RESTRICTED", environment_key="PC-TEST__antigravity-cli",
                              applies_when="sandbox shell", notes="scope: environment; observed: shell blocked")
            for i in range(12):
                v.observe_pattern(pattern_id=f"noise-{i}", version="1", task_family="codex_validation",
                                  outcome="VALIDATED", environment_key="PC-TEST__codex-desktop", notes="noise")

            # Runs: 4 OUTCOME_UNKNOWN, 2 FAILED, 3 FIRST_PASS_ACCEPTED in commercial_campaign.
            for _ in range(4):
                r = v.start_run(project_id="E", task_family="commercial_campaign", description="unknown")
                v.close_run(r["run_id"], outcome="OUTCOME_UNKNOWN")
            for _ in range(2):
                r = v.start_run(project_id="E", task_family="commercial_campaign", description="failed")
                v.close_run(r["run_id"], outcome="FAILED")
            for _ in range(3):
                r = v.start_run(project_id="E", task_family="commercial_campaign", description="ok")
                v.close_run(r["run_id"], outcome="FIRST_PASS_ACCEPTED")

            ctx = v.query_context(task_family="commercial_campaign", query="mount", limit=5)
            lessons = ctx["environment_lessons"]
            keys = {(l["pattern_id"], l["environment_key"]) for l in lessons}
            check(("g-mount-access", "PC-TEST__codex-desktop") in keys and ("g-mount-access", "PC-TEST__antigravity-cli") in keys,
                  f"same pattern_id kept separate per environment_key: {keys}")
            codex_g = next(l for l in lessons if l["environment_key"] == "PC-TEST__codex-desktop")
            check(codex_g["has_conflicting_outcomes"] is True and codex_g["requires_current_verification"] is True
                  and len(codex_g["distinct_conditions_or_conflicts"]) == 2, f"conflicts preserved: {codex_g}")
            alt = ctx["known_alternate_environments"][0]
            check("capabilities_summary" in alt and "capabilities" not in alt, "alternate profiles compact by default")
            alt_full = v.query_context(task_family="commercial_campaign", full_profiles=True)["known_alternate_environments"][0]
            check("capabilities" in alt_full, "full-profiles restores full payload")

            evc = ctx["evaluative_run_counts"]
            check(evc["total_closed"] == 9 and evc["evaluative_closed"] == 5
                  and evc["positive_outcomes"] == 3 and evc["negative_or_rework_outcomes"] == 2
                  and evc["non_evaluative_closed"] == 4 and evc["auto_override_allowed"] is False
                  and evc["has_precautionary_negative_signal"] is True,
                  f"evaluative counts accurate: {evc}")

            # Criticità C (§4.4): 3 all-failed evaluative runs never yield positive maturity; 1 verified negative sets precautionary signal.
            from awa_vault import _compute_evaluative_run_counts
            c_all_fail = _compute_evaluative_run_counts([{"outcome": "FAILED", "reconciliation_status": "VERIFIED"} for _ in range(3)])
            check(c_all_fail["verified_positive_outcomes"] == 0 and c_all_fail["indicative_sample_maturity"] is False
                  and c_all_fail["has_precautionary_negative_signal"] is True, f"3 failures rejected as maturity: {c_all_fail}")
            c_unver = _compute_evaluative_run_counts([{"outcome": "FIRST_PASS_ACCEPTED", "reconciliation_status": "PARTIAL"} for _ in range(3)])
            check(c_unver["verified_positive_outcomes"] == 0 and c_unver["partial_or_unverified_positive_outcomes"] == 3
                  and c_unver["indicative_sample_maturity"] is False, f"3 partial runs do not claim verified maturity: {c_unver}")
            c_one_neg = _compute_evaluative_run_counts([{"outcome": "FIRST_PASS_ACCEPTED", "reconciliation_status": "INCONSISTENT"}])
            check(c_one_neg["positive_outcomes"] == 0 and c_one_neg["inconsistent_reconciliation_outcomes"] == 1
                  and c_one_neg["has_precautionary_negative_signal"] is True, f"1 inconsistent run flagged precautionary: {c_one_neg}")
        finally:
            v.close()


def reroute_projection_checks():
    """run.rerouted must never overwrite run.execution actual_json and must survive rebuild-cache."""
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        cfg = AWAConfig(mode="LOCAL", vault_root=str(base / "vault"), device_id="PC-RR", environment_id="codex-desktop",
                        config_path=base / "rr.json", cache_db=str(base / "rr.db"))
        cfg.save()
        v = AWAVault(cfg)
        try:
            r = v.start_run(project_id="RR", task_family="selective_contract", description="reroute separation")
            v.recommend(r["run_id"], {"plan_id": "P1"})
            v.reroute(r["run_id"], {"previous_plan_id": "P1", "new_plan_id": "P2", "trigger": "RESOURCE_UNAVAILABLE"})
            v.record_execution(r["run_id"], {"reconciles_plan_id": "P1", "reconciliation_level": "SUMMARY",
                                             "verification_results": {"execution_status": "COMPLETED", "user_acceptance": "UNKNOWN"}})
            v.close_run(r["run_id"], outcome="REROUTED")
            row = dict(v.conn.execute("SELECT actual_json,last_reroute_json,reroute_count FROM run_state WHERE run_id=?", (r["run_id"],)).fetchone())
            check("reconciles_plan_id" in row["actual_json"] and "P2" in row["last_reroute_json"] and row["reroute_count"] == 1,
                  f"reroute kept separate from actual_json: {row}")
            v.rebuild_cache()
            row2 = dict(v.conn.execute("SELECT actual_json,last_reroute_json,reroute_count FROM run_state WHERE run_id=?", (r["run_id"],)).fetchone())
            check(row == row2, "reroute separation survives rebuild-cache")
            v.compact()
            recent = json.loads((base / "vault" / "index" / "recent-runs.json").read_text(encoding="utf-8"))
            check(recent[0]["reroute_count"] == 1 and recent[0]["execution_status"] == "COMPLETED", "recent-runs includes additive fields")
        finally:
            v.close()


def identity_checks():
    """Several environments on one device share one configuration and Vault without misattribution."""
    cli = [sys.executable, str(SCRIPTS / "awa_cli.py")]
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        vault = base / "shared" / "AWA"
        # An older-style configuration: only the fields earlier versions wrote.
        cfg_path = base / "config.json"
        cfg_path.write_text(json.dumps({"schema_version": "0.4", "mode": "SHARED_GOOGLE_DRIVE", "vault_root": str(vault),
                                        "device_id": "PC-1", "environment_id": "codex-desktop",
                                        "cache_db": str(base / "cache.db"), "shared_provider": "GOOGLE_DRIVE"}),
                            encoding="utf-8")
        original_config = cfg_path.read_bytes()
        from awa_vault import HOST_HINTS
        ignored = {"AWA_ENVIRONMENT_ID", "AWA_DEVICE_ID", *(entry[0] for entry in HOST_HINTS)}
        clean = {k: v for k, v in os.environ.items() if k not in ignored}

        def run(args, env_extra=None, expect=0):
            env = dict(clean, AWA_CONFIG_PATH=str(cfg_path), **(env_extra or {}))
            p = subprocess.run(cli + args, capture_output=True, text=True, env=env)
            check(p.returncode == expect, f"{args}: exit {p.returncode}, stderr {p.stderr.strip()}")
            check("Traceback" not in p.stderr, f"{args}: traceback")
            return json.loads(p.stdout) if expect == 0 and p.stdout.strip() else None

        def new_events(before):
            files = set((vault / "events").rglob("*.json")) if (vault / "events").exists() else set()
            return [json.loads(f.read_text(encoding="utf-8")) for f in sorted(files - before)]

        def snapshot():
            return set((vault / "events").rglob("*.json")) if (vault / "events").exists() else set()

        # No override: the configured identity, reported as such.
        status = run(["status"])
        check(status["environment_id"] == "codex-desktop" and status["identity_source"]["environment_id"] == "config",
              "configured identity without override")

        # Option, environment variable, and option over environment variable.
        before = snapshot()
        run(["--environment-id", "antigravity-desktop", "probe"])
        run(["probe"], {"AWA_ENVIRONMENT_ID": "claude-code"})
        run(["--environment-id", "claude-desktop", "probe"], {"AWA_ENVIRONMENT_ID": "ignored-by-option"})
        envs = sorted(e["environment"] for e in new_events(before))
        check(envs == ["antigravity-desktop", "claude-code", "claude-desktop"], f"probe attribution {envs}")
        status = run(["status"], {"AWA_ENVIRONMENT_ID": "claude-code", "AWA_DEVICE_ID": "PC-2"})
        check(status["environment_key"] == "PC-2__claude-code" and status["identity_source"] == {"environment_id": "env", "device_id": "env"},
              "status reports overridden identity and its source")

        # Every command that writes events uses the session identity.
        before = snapshot()
        flag = ["--environment-id", "antigravity-desktop"]
        rid = run(flag + ["run-start", "--project-id", "ID", "--task-family", "research", "--description", "Attribution"])["run_id"]
        run(flag + ["run-recommend", rid, "--json", "{}"])
        run(flag + ["run-execution", rid, "--json", "{}"])
        run(flag + ["run-reroute", rid, "--json", "{}"])
        obs = run(flag + ["observe-capability", "--resource-id", "m", "--capability", "c", "--assessment", "ok",
                          "--confidence", "LOW", "--evidence-type", "test"])
        run(flag + ["observe-skill", "--skill-id", "s", "--version", "1", "--outcome", "ok"])
        run(flag + ["observe-pattern", "--pattern-id", "p", "--version", "1", "--outcome", "ok"])
        run(flag + ["retract", obs["event_id"], "--reason", "test observation"])
        run(flag + ["close-latest", "--project-id", "ID", "--outcome", "OUTCOME_UNKNOWN"])
        written = new_events(before)
        check(len(written) == 9, f"nine events written, got {len(written)}")
        check(all(e["environment"] == "antigravity-desktop" and e["device_id"] == "PC-1" for e in written),
              "every event-writing command records the overridden environment")
        keys = {e["payload"].get("environment_key") for e in written if "environment_key" in e["payload"]}
        check(keys == {"PC-1__antigravity-desktop"}, f"observation environment keys {keys}")
        rid2 = run(["run-start", "--project-id", "ID2", "--description", "Codex run"])["run_id"]
        run(["run-close", rid2, "--outcome", "FIRST_PASS_ACCEPTED"], {"AWA_ENVIRONMENT_ID": "claude-code"})
        runs = {r["run_id"]: r for r in run(["query-context", "--limit", "20"])["relevant_runs"]}
        check(runs[rid]["environment"] == "antigravity-desktop" and runs[rid2]["environment"] == "codex-desktop",
              "runs keep the environment that started them")
        mine = run(flag + ["query-context", "--current-environment-only", "--limit", "20"])["relevant_runs"]
        check([r["run_id"] for r in mine] == [rid], "current-environment filter follows the override")
        profiles = {p["environment_key"] for p in run(["env-list"])}
        check({"PC-1__antigravity-desktop", "PC-1__claude-code", "PC-1__claude-desktop"} <= profiles,
              f"separate profiles per environment {profiles}")

        # Overrides never change the shared configuration; bad overrides are refused.
        check(cfg_path.read_bytes() == original_config, "configuration file unchanged by overrides")
        before = snapshot()
        run(["--environment-id", "  ", "probe"], expect=2)
        run(["probe"], {"AWA_ENVIRONMENT_ID": ""}, expect=2)
        run(["--environment-id", "x", "init-local", "--device-id", "D", "--environment-id", "E", "--vault", str(base / "v2")], expect=2)
        check(new_events(before) == [] and cfg_path.read_bytes() == original_config, "refused overrides write nothing")
        cfg = AWAConfig.load(cfg_path).with_identity_overrides(environment_id="other", environ={})
        try:
            cfg.save()
            check(False, "an overridden configuration must not be saved")
        except ValueError:
            pass
        check(AWAConfig.load(cfg_path).with_identity_overrides(environ={}).identity_source ==
              {"environment_id": "config", "device_id": "config"}, "no override keeps configured identity")

        # Host indicators only suggest an identity; they never change it.
        from awa_vault import host_environment_hint
        ide = {"ANTIGRAVITY_AUTH_SUCCESS_APP": "antigravity-ide", "DATA_CLOUD_CURR_IDE_NAME": "antigravityide",
               "ANTIGRAVITY_VSCODE_HOST": "1"}
        hint = host_environment_hint(ide)
        check(hint["suggested_environment_id"] == "antigravity-ide" and hint["applied"] is False and len(hint["evidence"]) == 3,
              "Antigravity IDE indicators suggest antigravity-ide")
        check(host_environment_hint({}) is None and host_environment_hint({"CLAUDECODE": "1"}) is None,
              "no suggestion without recognized indicators")
        check(host_environment_hint({"ANTIGRAVITY_AUTH_SUCCESS_APP": "antigravity-desktop", "ANTIGRAVITY_VSCODE_HOST": "1"})["suggested_environment_id"] is None,
              "conflicting indicators give no suggestion")
        cli_vars = {"ANTIGRAVITY_AGENT": "1", "ANTIGRAVITY_LS_VERSION": "cli-1.5.27",
                    "ANTIGRAVITY_APP_DATA_DIR": "D:\\Profiles\\x1\\.gemini\\antigravity-cli",
                    "ANTIGRAVITY_PROJECT_ID": "default-cli-project"}
        hint = host_environment_hint(cli_vars)
        check(hint["suggested_environment_id"] == "antigravity-cli" and
              hint["evidence"] == ["ANTIGRAVITY_APP_DATA_DIR", "ANTIGRAVITY_PROJECT_ID"],
              "Antigravity CLI indicators suggest antigravity-cli, naming variables only")
        check("Profiles" not in json.dumps(hint), "a hint never repeats path values")
        check(host_environment_hint({"ANTIGRAVITY_APP_DATA_DIR": "/opt/profiles/x1/.gemini/antigravity-cli/"})["suggested_environment_id"] == "antigravity-cli",
              "path separators of any system")
        check(host_environment_hint({"ANTIGRAVITY_LS_VERSION": "cli-2.39.0", "ANTIGRAVITY_AGENT": "1"}) is None,
              "variables shared by IDE and CLI give no suggestion")
        check(host_environment_hint({"ANTIGRAVITY_APP_DATA_DIR": "/x/antigravity-other"}) is None,
              "unknown folder names are not guessed")
        status = run(["status"], ide)
        check(status["environment_id"] == "codex-desktop" and status["host_hint"]["suggested_environment_id"] == "antigravity-ide"
              and "antigravity-ide" in status.get("identity_note", ""), "status suggests without applying")
        status = run(["--environment-id", "antigravity-ide", "status"], ide)
        check(status["environment_id"] == "antigravity-ide" and "identity_note" not in status, "no note when identity matches")
        check(run(["status"])["host_hint"] is None, "no host hint outside a recognized host")


def validation_checks():
    from awa_vault import check_event_file, validate_event
    example = json.loads((ROOT / "templates" / "event.example.json").read_text(encoding="utf-8"))
    check(validate_event(example) == [], f"template event is valid: {validate_event(example)}")
    bad = dict(example, event_id="01EXAMPLEULID00000000000000", occurred_at="2026-09-26 00:00", extra=1)
    problems = " | ".join(validate_event(bad))
    for needle in ("event_id", "occurred_at", "unknown header fields"):
        check(needle in problems, f"validator reports {needle}")
    retraction = dict(example, event_type="event.retracted", run_id=None, payload={"target_event_id": example["event_id"], "reason": "r"})
    check(any("itself" in e for e in validate_event(retraction)), "self-retraction rejected")
    check(any("reserved" in e for e in validate_event(dict(example, event_type="project.updated"))), "reserved type rejected")

    cli = [sys.executable, str(SCRIPTS / "awa_cli.py")]
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        env = dict(os.environ, AWA_CONFIG_PATH=str(base / "missing" / "config.json"))
        good = base / "events" / "2026" / "09" / f"{example['event_id']}__run.started__{example['run_id']}__EXAMPLE_PROJECT__antigravity-local.json"
        good.parent.mkdir(parents=True)
        good.write_text(json.dumps(example), encoding="utf-8")
        p = subprocess.run(cli + ["validate-event", str(good)], capture_output=True, text=True, env=env)
        out = json.loads(p.stdout)
        check(p.returncode == 0 and out["valid"] and len(out["sha256"]) == 64, "validate-event works without configuration")
        check(check_event_file(good)["bytes"] == good.stat().st_size, "size reported")
        misplaced = base / "events" / "2026" / "10" / good.name
        misplaced.parent.mkdir(parents=True)
        misplaced.write_bytes(good.read_bytes())
        renamed = good.parent / "event.json"
        renamed.write_bytes(good.read_bytes())
        broken = good.parent / "broken.json"
        broken.write_text("{broken", encoding="utf-8")
        p = subprocess.run(cli + ["validate-event", str(misplaced), str(renamed), str(broken)], capture_output=True, text=True, env=env)
        out = json.loads(p.stdout)
        check(p.returncode == 1 and not any(r["valid"] for r in out), "invalid files reported with exit code 1")
        check("2026/10" in out[0]["errors"][0] and "start with" in out[1]["errors"][0], "location and name problems explained")

        cfg = AWAConfig(mode="LOCAL", vault_root=str(base / "vault"), device_id="PC-V", environment_id="validate",
                        config_path=base / "v.json", cache_db=str(base / "v.db"))
        v = AWAVault(cfg)
        try:
            for kwargs in ({"event_type": "project.updated"}, {"event_type": "run.started", "run_id": "R_BAD"},
                           {"event_type": "capability.observed", "payload": {"resource_id": "x"}}):
                etype = kwargs.pop("event_type")
                try:
                    v.write_event(etype, **kwargs)
                    check(False, f"invalid {etype} must not be written")
                except ValueError:
                    pass
            check(not list((base / "vault" / "events").rglob("*.json")), "invalid events leave no file")
        finally:
            v.close()


if __name__ == "__main__":
    main()
