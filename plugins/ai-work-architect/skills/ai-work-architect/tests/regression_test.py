#!/usr/bin/env python3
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
    with mock.patch.object(awa_vault.shutil, "which", return_value=None):
        check(awa_vault.detect_local_capabilities()["git"] == {"status": "UNAVAILABLE", "evidence": "not_found"}, "missing tool")
    with mock.patch.object(awa_vault.shutil, "which", return_value="/usr/bin/git"), \
         mock.patch.object(awa_vault.subprocess, "run", side_effect=PermissionError("sandbox")):
        git = awa_vault.detect_local_capabilities()["git"]
        check(git["status"] == "UNAVAILABLE" and git["evidence"] == "installed_not_runnable", "installed but blocked is not available")
    failed = subprocess.CompletedProcess(["git"], 1, "", "denied")
    with mock.patch.object(awa_vault.shutil, "which", return_value="/usr/bin/git"), \
         mock.patch.object(awa_vault.subprocess, "run", return_value=failed):
        check(awa_vault.detect_local_capabilities()["git"]["status"] == "UNAVAILABLE", "failing tool is not available")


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
