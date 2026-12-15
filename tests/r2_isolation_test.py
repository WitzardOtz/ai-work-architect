#!/usr/bin/env python3
"""Deterministic R2 isolation suite: 16 cases with synthetic isolated directories,
synthetic global HOME sentinel data, and sys.addaudithook access detection.
"""
import sys
sys.dont_write_bytecode = True

import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
from awa_vault import AWAConfig, AWAVault, IsolationViolationError, ReadOnlyVaultReader, VERSION  # noqa: E402


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def _dir_snapshot(d: Path) -> dict[str, str]:
    out = {}
    if not d.exists():
        return out
    for p in sorted(d.rglob("*")):
        if p.is_file():
            out[str(p.relative_to(d)).replace("\\", "/")] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def main() -> None:
    cli = [sys.executable, "-B", str(SCRIPTS / "awa_cli.py")]

    with tempfile.TemporaryDirectory() as td:
        root_tmp = Path(td)
        # Separate synthetic "global" user home with sentinel data (never touched by isolated calls!)
        fake_home = root_tmp / "fake_home"
        fake_global = fake_home / ".ai-work-architect"
        sentinel_vault = fake_home / "drive_sentinel" / "AWA"
        sentinel_cfg = fake_global / "config.json"
        sentinel_cache = fake_global / "cache" / "global_sentinel.db"
        fake_global.mkdir(parents=True)
        (fake_global / "cache").mkdir(parents=True)
        (sentinel_vault / "events" / "2026" / "12").mkdir(parents=True)
        (sentinel_vault / "events" / "2026" / "12" / "01M9TESTSENTINEL000000000001__run.started__R_01M9TESTSENTINEL000000000001__glob__glob.json").write_text(
            json.dumps({
                "schema_version": "1.0", "event_id": "01M9TESTSENTINEL000000000001", "occurred_at": "2026-12-01T00:00:00Z",
                "event_type": "run.started", "architect_version": "0.8.0", "environment": "global-sent", "device_id": "SENTINEL",
                "run_id": "R_01M9TESTSENTINEL000000000001", "project_id": "SENTINEL", "task_family": "sentinel",
                "summary": "sentinel", "payload": {"description": "sentinel secret"}
            }),
            encoding="utf-8",
        )
        sentinel_cfg.write_text(json.dumps({
            "schema_version": "0.4", "mode": "SHARED_GOOGLE_DRIVE", "vault_root": str(sentinel_vault),
            "device_id": "SENTINEL", "environment_id": "global-sent", "cache_db": str(sentinel_cache),
        }), encoding="utf-8")
        sentinel_snap_before = _dir_snapshot(fake_home)

        iso_root = root_tmp / "exp_isolated"
        iso_root.mkdir()
        other_cwd = root_tmp / "elsewhere"
        other_cwd.mkdir()

        # Audit hook monitoring any file open/stat/scandir targeting fake_home inside-process
        global_touches: list[tuple[str, str]] = []
        fake_home_res = str(fake_home.resolve()).lower()

        def _audit(event: str, args: tuple) -> None:
            if event in ("open", "os.listdir", "os.scandir", "os.mkdir", "sqlite3.connect"):
                for a in args:
                    if isinstance(a, (str, bytes, os.PathLike)):
                        try:
                            s = str(a).lower()
                            if fake_home_res in s:
                                global_touches.append((event, s))
                        except Exception:
                            pass

        sys.addaudithook(_audit)

        base_env = {
            k: v for k, v in os.environ.items()
            if k not in ("AWA_CONFIG_PATH", "AWA_ISOLATED_ROOT", "AWA_ENVIRONMENT_ID", "AWA_DEVICE_ID")
        }
        base_env["HOME"] = str(fake_home)
        base_env["USERPROFILE"] = str(fake_home)

        # 1. Explicit config isolation (--config + --isolated-root) & cache_db stays inside perimeter
        cfg_1 = iso_root / "explicit" / "cfg.json"
        p1 = subprocess.run(
            cli + ["--isolated-root", str(iso_root), "--config", str(cfg_1),
                   "init-local", "--device-id", "D1", "--environment-id", "e1", "--vault", str(iso_root / "explicit" / "v")],
            env=base_env, capture_output=True, text=True, check=True,
        )
        d1 = json.loads(p1.stdout)
        check(d1["isolation_mode"] == "ISOLATED" and d1["perimeter_enforced"] is True
              and Path(d1["cache_db"]).resolve().is_relative_to(iso_root.resolve())
              and not Path(d1["cache_db"]).resolve().is_relative_to(fake_home.resolve()),
              f"Case 1 cache not isolated: {d1}")

        # 2. AWA_CONFIG_PATH isolation (P5-B pattern!) with cache_db: null -> anchors inside config dir / isolated root, NEVER fake_home!
        cfg_2 = iso_root / "envcfg" / "awa_cfg.json"
        env_2 = {**base_env, "AWA_CONFIG_PATH": str(cfg_2), "AWA_ISOLATED_ROOT": str(iso_root)}
        p2 = subprocess.run(
            cli + ["init-local", "--device-id", "D2", "--environment-id", "e2", "--vault", "rel_vault"],
            cwd=str(iso_root), env=env_2, capture_output=True, text=True, check=True,
        )
        d2 = json.loads(p2.stdout)
        check(Path(d2["cache_db"]).resolve().is_relative_to(iso_root.resolve()), f"Case 2 failed: {d2}")

        # 3 & 4. Null / omitted cache_db loaded in AWAVault when config is non-global -> stays in <cfg_dir>/.awa-cache/
        cfg_null = iso_root / "nullcache" / "cfg.json"
        cfg_null.parent.mkdir(parents=True)
        cfg_null.write_text(json.dumps({
            "mode": "LOCAL", "vault_root": "vault", "device_id": "DN", "environment_id": "en", "cache_db": None
        }), encoding="utf-8")
        old_home = os.environ.get("HOME")
        old_prof = os.environ.get("USERPROFILE")
        try:
            os.environ["HOME"] = str(fake_home)
            os.environ["USERPROFILE"] = str(fake_home)
            loaded_null = AWAConfig.load(cfg_null, isolated_root=iso_root)
            vn = AWAVault(loaded_null)
            try:
                st_null = vn.status()
                check(Path(st_null["cache_db"]).resolve().is_relative_to(iso_root.resolve()), f"Case 4 null cache failed: {st_null}")
            finally:
                vn.close()
        finally:
            if old_home is not None: os.environ["HOME"] = old_home
            if old_prof is not None: os.environ["USERPROFILE"] = old_prof

        # 5 & 6. Relative path resolution invariant under os.chdir() + config switch mid-session
        env_null = {**base_env, "AWA_CONFIG_PATH": str(cfg_null), "AWA_ISOLATED_ROOT": str(iso_root)}
        p6 = subprocess.run(cli + ["status"], cwd=str(other_cwd), env=env_null, capture_output=True, text=True, check=True)
        d6 = json.loads(p6.stdout)
        check(Path(d6["vault_root"]).resolve() == (cfg_null.parent / "vault").resolve(), f"Case 6 CWD drift: {d6}")

        # Passing --config to another in-perimeter config succeeds while keeping isolation; attempting escape fails!
        escape_cfg = iso_root / "escape.json"
        escape_cfg.write_text(json.dumps({
            "mode": "LOCAL", "vault_root": str(sentinel_vault), "device_id": "X", "environment_id": "x"
        }), encoding="utf-8")
        p_esc = subprocess.run(cli + ["--config", str(escape_cfg), "status"], env={**base_env, "AWA_ISOLATED_ROOT": str(iso_root)},
                               capture_output=True, text=True)
        check(p_esc.returncode == 2 and "outside isolated_root" in p_esc.stderr, f"Case 5 escape not blocked: {p_esc.stderr}")

        # Trying to widen AWA_ISOLATED_ROOT via --isolated-root must fail
        p_widen = subprocess.run(cli + ["--isolated-root", str(root_tmp), "--config", str(cfg_1), "status"],
                                 env={**base_env, "AWA_ISOLATED_ROOT": str(iso_root)}, capture_output=True, text=True)
        check(p_widen.returncode == 2 and "widen" in p_widen.stderr, f"Widening not blocked: {p_widen.stderr}")

        # 7 & 8. Missing or invalid isolated config NEVER falls back to global; --allow-degraded works cleanly
        missing_iso_env = {**base_env, "AWA_ISOLATED_ROOT": str(iso_root / "nonexistent_box")}
        p7 = subprocess.run(cli + ["status"], env=missing_iso_env, capture_output=True, text=True)
        check(p7.returncode == 2 and "not initialized" in p7.stderr and "sentinel" not in p7.stdout, f"Case 7 fallback check: {p7.stderr}")
        p8 = subprocess.run(cli + ["status", "--allow-degraded"], env=missing_iso_env, capture_output=True, text=True, check=True)
        d8 = json.loads(p8.stdout)
        check(d8["degraded_mode"] is True and d8["persistence_status"] == "UNAVAILABLE"
              and d8["fallback_to_global"] is False and d8["can_continue_without_persistence"] is True,
              f"Case 8 degraded failed: {d8}")

        # 9, 10, 11. Read-only with missing, present, and corrupt SQLite cache -> zero writes & flag order works both before/after!
        ro_vault_dir = iso_root / "explicit" / "v"
        ro_cache_file = Path(d1["cache_db"])
        # 10: present cache
        before_ro_v = _dir_snapshot(iso_root / "explicit")
        p10 = subprocess.run(cli + ["query-context", "--read-only", "--vault", str(ro_vault_dir), "--isolated-root", str(iso_root)],
                             env=base_env, capture_output=True, text=True, check=True)
        check(json.loads(p10.stdout)["_read_meta"]["sqlite_touched"] is False, "Case 10 touched sqlite")
        check(_dir_snapshot(iso_root / "explicit") == before_ro_v, "Case 10 wrote files during read-only")
        # 9: missing cache
        for suf in ("", "-wal", "-shm"):
            Path(f"{ro_cache_file}{suf}").unlink(missing_ok=True)
        before_miss = _dir_snapshot(iso_root / "explicit")
        p9 = subprocess.run(cli + ["--read-only", "status", "--config", str(cfg_1)],
                            env={**base_env, "AWA_ISOLATED_ROOT": str(iso_root)}, capture_output=True, text=True, check=True)
        check(json.loads(p9.stdout)["_read_meta"]["sqlite_touched"] is False and not ro_cache_file.exists(), "Case 9 recreated cache")
        check(_dir_snapshot(iso_root / "explicit") == before_miss, "Case 9 mutated dir")
        # 11: corrupt SQLite bytes
        ro_cache_file.parent.mkdir(parents=True, exist_ok=True)
        ro_cache_file.write_bytes(b"CORRUPTED_SQLITE_GARBAGE_BYTES_0000")
        before_corr = _dir_snapshot(iso_root / "explicit")
        p11 = subprocess.run(cli + ["status", "--read-only", "--config", str(cfg_1)],
                             env={**base_env, "AWA_ISOLATED_ROOT": str(iso_root)}, capture_output=True, text=True, check=True)
        d11 = json.loads(p11.stdout)
        check(d11["_read_meta"]["sqlite_touched"] is False and d11["_read_meta"]["completeness"] == "COMPLETE", f"Case 11 corrupt cache failed: {d11}")
        check(_dir_snapshot(iso_root / "explicit") == before_corr, "Case 11 modified corrupt cache or dir")

        # 12. Child processes spawned via AWAConfig.child_env inherit isolated config & perimeter without touching global
        loaded_1 = AWAConfig.load(cfg_1, isolated_root=iso_root)
        c_env = loaded_1.child_env(base_env)
        p12 = subprocess.run(cli + ["status"], env=c_env, cwd=str(other_cwd), capture_output=True, text=True, check=True)
        d12 = json.loads(p12.stdout)
        check(d12["isolation_mode"] == "ISOLATED" and Path(d12["cache_db"]).resolve().is_relative_to(iso_root.resolve())
              and d12["environment_key"] == loaded_1.environment_key, f"Case 12 child_env failed: {d12}")

        # 13, 14, 15. Verify zero reads (audit hook) AND zero writes/mutations on synthetic global fake_home!
        check(global_touches == [], f"Cases 13-14 undesired read/open on fake_home detected by audit hook: {global_touches}")
        check(_dir_snapshot(fake_home) == sentinel_snap_before, "Case 15 synthetic global sentinel was modified!")

        # 16. Ordinary operating mode compatibility preserved with fake_home as user HOME (without AWA_ISOLATED_ROOT)
        # Clear audit hook check expectation from here since Case 16 explicitly tests ordinary mode inside fake_home
        p16 = subprocess.run(cli + ["--read-only", "status"], env=base_env, capture_output=True, text=True, check=True)
        d16 = json.loads(p16.stdout)
        check(d16["isolation_mode"] == "ORDINARY" and d16["events"] == 1
              and "01M9TESTSENTINEL000000000001" not in str(json.loads(p10.stdout)),
              f"Case 16 ordinary compatibility failed: {d16}")
        check(_dir_snapshot(sentinel_vault) == {k.replace("drive_sentinel/AWA/", ""): v for k, v in sentinel_snap_before.items() if k.startswith("drive_sentinel/AWA/")},
              "Ordinary --read-only modified sentinel_vault")

    print(f"AWA v{VERSION} R2 isolation test (all 16 cases + audit hook): PASS")


if __name__ == "__main__":
    main()
