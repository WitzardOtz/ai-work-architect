#!/usr/bin/env python3
"""Deterministic regression suite for RC4 Block A technical closure (rc4-block-a-final).

Covers:
- Intervention A (A01-A10): Mixed/partial/not-executed/contradictory structured technical evidence,
  lesson & Fast-Path non-promotion, SQLite/ReadOnlyVaultReader/index/rebuild_cache parity, and 0.12->0.13 cache invalidation.
- Intervention B (B01-B16): Preservation of config-defined isolated_root across init-local/init-shared,
  rejection of widening/malformed/external targets, relative paths, direct save() guard, sys.addaudithook,
  and zero-mutation SHA-256 invariance.
"""
from __future__ import annotations
import sys
sys.dont_write_bytecode = True

import hashlib
import io
import json
import os
import sqlite3
import subprocess
import tempfile
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import awa_cli  # noqa: E402
from awa_vault import (  # noqa: E402
    AWAConfig,
    AWAVault,
    CACHE_VERSION,
    ENV_CONFIG_PATH,
    ENV_ISOLATED_ROOT,
    IsolationViolationError,
    ReadOnlyVaultReader,
    SCHEMA_VERSION,
    VERSION,
    _evaluate_technical_verification,
)

CLI = [sys.executable, "-B", str(SCRIPTS / "awa_cli.py")]
TS1 = "2026-12-14T20:00:00Z"


def record(results: List[Dict[str, Any]], cid: str, ok: bool, detail: str) -> None:
    results.append({"id": cid, "ok": bool(ok), "detail": detail})


def _snapshot_tree(root: Path) -> Dict[str, str]:
    out: Dict[str, str] = {}
    if not root.exists():
        return out
    for p in sorted(root.rglob("*")):
        if p.is_file():
            out[str(p.relative_to(root)).replace("\\", "/")] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def _sim_acc_verifier(ctx: Dict[str, Any]) -> bool:
    acc = ctx.get("acceptance") or {}
    return bool(
        acc.get("provenance") in {"runtime_attested", "dedicated_human_mechanism"}
        and acc.get("attested_by") == "sim_host_approval_channel"
        and acc.get("confirmed_after_delivery") is True
        and acc.get("pertinent_to_result") is True
        and acc.get("actor_type") != "model"
    )


def _new_vault(base: Path, name: str, *, acceptance_verifier=None) -> tuple[AWAConfig, AWAVault]:
    vdir = base / name
    vdir.mkdir(parents=True, exist_ok=True)
    cfg_path = vdir / "cfg.json"
    vault_dir = vdir / "vault"
    cfg_path.write_text(json.dumps({
        "config_version": "0.1",
        "device_id": f"dev-{name}",
        "environment_id": f"env-{name}",
        "mode": "LOCAL",
        "vault_root": str(vault_dir),
        "cache_db": str(vdir / "cache.sqlite"),
        "isolated_root": str(vdir),
    }), encoding="utf-8")
    cfg = AWAConfig.load(cfg_path, isolated_root=vdir)
    kwargs = {"acceptance_verifier": acceptance_verifier} if acceptance_verifier is not None else {}
    return cfg, AWAVault(cfg, **kwargs)


def run_all_checks() -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    base_tv = {"status": "PASSED", "method": "deterministic", "subject": "check", "exit_code": 0}

    with tempfile.TemporaryDirectory() as td:
        base = Path(td).resolve()

        # =====================================================================
        # INTERVENTION A (A01-A10)
        # =====================================================================

        # A01: [{"passed": true}, {"status": "PARTIAL"}] -> PARTIAL, verified=False
        a01 = _evaluate_technical_verification({**base_tv, "results": [{"passed": True}, {"status": "PARTIAL"}]})
        record(
            results, "A01",
            a01.get("status") == "PARTIAL" and a01.get("verified") is False and a01.get("evidence_supported") is False,
            str(a01),
        )

        # A02: [{"status": "NOT_TESTED"}] -> NOT_PERFORMED (not PASSED, not FAILED), verified=False
        a02 = _evaluate_technical_verification({**base_tv, "results": [{"status": "NOT_TESTED"}]})
        record(
            results, "A02",
            a02.get("status") == "NOT_PERFORMED" and a02.get("verified") is False and a02.get("evidence_supported") is False,
            str(a02),
        )

        # A03: [{"passed": true, "status": "FAILED"}] -> contradictory FAILED, verified=False
        a03 = _evaluate_technical_verification({**base_tv, "results": [{"passed": True, "status": "FAILED"}]})
        record(
            results, "A03",
            a03.get("status") == "FAILED" and a03.get("qualification") == "CONTRADICTORY_EVIDENCE_FAILED"
            and a03.get("verified") is False and a03.get("evidence_supported") is False
            and "contradictory_result_item" in (a03.get("limits") or []),
            str(a03),
        )

        # A04: [{"passed": true, "failed_checks": 1}] -> contradictory FAILED, verified=False
        a04 = _evaluate_technical_verification({**base_tv, "results": [{"passed": True, "failed_checks": 1}]})
        record(
            results, "A04",
            a04.get("status") == "FAILED" and a04.get("qualification") == "CONTRADICTORY_EVIDENCE_FAILED"
            and a04.get("verified") is False and a04.get("evidence_supported") is False
            and "contradictory_result_item" in (a04.get("limits") or []),
            str(a04),
        )

        # A05: [{"passed": true}, {"passed": false}] -> PARTIAL, verified=False, counts visible
        a05 = _evaluate_technical_verification({**base_tv, "results": [{"passed": True}, {"passed": False}]})
        record(
            results, "A05",
            a05.get("status") == "PARTIAL" and a05.get("verified") is False
            and a05.get("passed_count") == 1 and a05.get("failed_count") == 1,
            str(a05),
        )

        # A06: [{"passed": true}] -> PASSED, verified=True, evidence_supported=True, independent=False
        a06 = _evaluate_technical_verification({**base_tv, "results": [{"passed": True}]})
        record(
            results, "A06",
            a06.get("status") == "PASSED" and a06.get("verified") is True
            and a06.get("evidence_supported") is True and a06.get("independent") is False,
            str(a06),
        )

        # A07_EXIT_ONLY: exit_code=0 without structured results -> PASSED, verified=True (rule 7)
        a07 = _evaluate_technical_verification(dict(base_tv))
        record(results, "A07_EXIT_ONLY", a07.get("status") == "PASSED" and a07.get("verified") is True, str(a07))

        # A08_EXTRA_META: extra unknown metadata in results does not break positive check (rule 8)
        a08 = _evaluate_technical_verification({
            **base_tv,
            "results": [{"passed": True, "duration_ms": 14, "extra_tag": "ignored"}],
        })
        record(results, "A08_EXTRA_META", a08.get("status") == "PASSED" and a08.get("verified") is True, str(a08))

        # A09_LESSONS_PROPAGATION: VALIDATED lessons across SQLite, ReadOnlyVaultReader, compact, rebuild_cache
        cfg_l, vl = _new_vault(base, "a09_lessons")
        lesson_cases = {
            "pat.a01": {**base_tv, "results": [{"passed": True}, {"status": "PARTIAL"}]},
            "pat.a02": {**base_tv, "results": [{"status": "NOT_TESTED"}]},
            "pat.a03": {**base_tv, "results": [{"passed": True, "status": "FAILED"}]},
            "pat.a04": {**base_tv, "results": [{"passed": True, "failed_checks": 1}]},
            "pat.a05": {**base_tv, "results": [{"passed": True}, {"passed": False}]},
            "pat.a06": {**base_tv, "results": [{"passed": True}]},
        }
        for idx, (pid, tv_obj) in enumerate(lesson_cases.items()):
            vl.observe_pattern(
                pattern_id=pid, version="1.0", task_family=f"tf_{pid}",
                outcome="VALIDATED", technical_verification=tv_obj,
                notes=f"applies_when: tf_{pid}; scope: environment; observed: o{idx}; solution: s{idx}; evidence: e{idx}",
            )
        vl.observe_skill(
            skill_id="sk.a02", version="1.0", task_family="tf_sk_a02",
            outcome="VALIDATED", technical_verification={**base_tv, "results": [{"status": "NOT_TESTED"}]},
            notes="applies_when: tf_sk_a02; scope: environment; observed: o; solution: s; evidence: e",
        )
        vl.compact()
        idx_pats = json.loads((Path(cfg_l.vault_root) / "index" / "patterns.json").read_text(encoding="utf-8"))
        ro_l = ReadOnlyVaultReader(
            vault_root=Path(cfg_l.vault_root), device_id=cfg_l.device_id,
            environment_id=cfg_l.environment_id, isolated_root=cfg_l.effective_isolated_root(),
            config_path=Path(cfg_l.config_path),
        )

        a09_ok = True
        a09_details: List[str] = []
        for pid in lesson_cases:
            expect_pos = (pid == "pat.a06")
            qc_sql = vl.query_context(task_family=f"tf_{pid}", query=pid)
            qc_ro = ro_l.query_context(task_family=f"tf_{pid}", query=pid)
            el_sql = [e for e in qc_sql["environment_lessons"] if e.get("pattern_id") == pid]
            el_ro = [e for e in qc_ro["environment_lessons"] if e.get("pattern_id") == pid]
            idx_e = [e for e in idx_pats if e.get("pattern_id") == pid]
            if not (len(el_sql) == len(el_ro) == len(idx_e) == 1):
                a09_ok = False
                a09_details.append(f"{pid}: missing")
                continue
            ls, lr, li = el_sql[0], el_ro[0], idx_e[0]
            cond = (
                ls["technical_verified"] is expect_pos
                and lr["technical_verified"] is expect_pos
                and li["technical_verified"] is expect_pos
                and ls["fast_path_eligible"] is expect_pos
                and lr["fast_path_eligible"] is expect_pos
                and ls["requires_current_verification"] is (not expect_pos)
                and lr["requires_current_verification"] is (not expect_pos)
                and bool(ls["technical_verification"].get("limits"))
            )
            if not cond:
                a09_ok = False
                a09_details.append(f"{pid}: tv={ls['technical_verified']} fp={ls['fast_path_eligible']} req={ls['requires_current_verification']}")
        sk_ro = ro_l.query_context(task_family="tf_sk_a02", query="sk.a02")["environment_lessons"]
        if not (len(sk_ro) == 1 and sk_ro[0]["technical_verified"] is False and sk_ro[0]["fast_path_eligible"] is False and sk_ro[0]["requires_current_verification"] is True):
            a09_ok = False
            a09_details.append(f"sk.a02: {sk_ro}")
        vl.rebuild_cache()
        qc_after_rb = vl.query_context(task_family="tf_pat.a03", query="pat.a03")["environment_lessons"]
        if not (len(qc_after_rb) == 1 and qc_after_rb[0]["fast_path_eligible"] is False and qc_after_rb[0]["technical_verified"] is False):
            a09_ok = False
            a09_details.append(f"rebuild pat.a03: {qc_after_rb}")
        vl.close()
        record(results, "A09_LESSONS_PROPAGATION", a09_ok, "; ".join(a09_details) or "all A01-A06 lessons qualified across SQLite/RO/index/rebuild")

        # A10_RUNS_AND_CACHE_REBUILD: run evaluative_run_counts parity & 0.12->0.13 SQLite auto-rebuild
        cfg_r, vr = _new_vault(base, "a10_runs", acceptance_verifier=_sim_acc_verifier)
        for cid, tv_obj in [
            ("a01", {**base_tv, "results": [{"passed": True}, {"status": "PARTIAL"}]}),
            ("a02", {**base_tv, "results": [{"status": "NOT_TESTED"}]}),
            ("a03", {**base_tv, "results": [{"passed": True, "status": "FAILED"}]}),
            ("a04", {**base_tv, "results": [{"passed": True, "failed_checks": 1}]}),
            ("a05", {**base_tv, "results": [{"passed": True}, {"passed": False}]}),
        ]:
            rid = vr.start_run(project_id="P", task_family="run_neg_prop", description=cid)["run_id"]
            vr.recommend(rid, {"plan_id": f"P_{cid}", "reconciliation_level": "STEP_RECONCILED",
                               "planned_steps": [{"step_id": "S1", "planned_units": {"logical_units": 5}}]})
            vr.record_execution(rid, {
                "reconciles_plan_id": f"P_{cid}", "reconciliation_level": "STEP_RECONCILED",
                "execution_status": "COMPLETED", "output_produced": True, "delivery_status": "DELIVERED",
                "delivery_id": "D1", "delivered_at": TS1, "technical_verification": tv_obj,
                "executed_units": [{"exec_id": "E1", "linked_step_ids": ["S1"], "relation_to_plan": "1:1",
                                    "actual_units": {"logical_units": 5, "delivered_units": 5, "batches_executed": 1}}],
            })
            vr.close_run(rid, outcome="FIRST_PASS_ACCEPTED", acceptance={
                "provenance": "runtime_attested", "attested_by": "sim_host_approval_channel",
                "confirmed_after_delivery": True, "pertinent_to_result": True, "actor_type": "human",
            })
        vr.compact()
        ec_sql = vr.query_context(task_family="run_neg_prop", limit=10)["evaluative_run_counts"]
        ro_r = ReadOnlyVaultReader(
            vault_root=Path(cfg_r.vault_root), device_id=cfg_r.device_id,
            environment_id=cfg_r.environment_id, isolated_root=cfg_r.effective_isolated_root(),
            config_path=Path(cfg_r.config_path), acceptance_verifier=_sim_acc_verifier,
        )
        ec_ro = ro_r.query_context(task_family="run_neg_prop", limit=10)["evaluative_run_counts"]
        vr.close()

        # Simulate stale 0.12 SQLite cache row and verify opening AWAVault rebuilds under CACHE_VERSION >= 0.13
        conn_old = sqlite3.connect(str(cfg_r.cache_db))
        conn_old.execute("UPDATE meta SET value='0.12' WHERE key='cache_schema'")
        conn_old.execute("UPDATE run_state SET technical_status='PASSED'")
        conn_old.commit()
        conn_old.close()
        vr2 = AWAVault(cfg_r, acceptance_verifier=_sim_acc_verifier)
        rebuilt_ver = vr2.conn.execute("SELECT value FROM meta WHERE key='cache_schema'").fetchone()[0]
        stale_pass_count = vr2.conn.execute("SELECT COUNT(*) FROM run_state WHERE technical_status='PASSED'").fetchone()[0]
        vr2.close()
        record(
            results, "A10_RUNS_AND_CACHE_REBUILD",
            tuple(int(x) for x in CACHE_VERSION.split(".")) >= (0, 13)
            and rebuilt_ver == CACHE_VERSION
            and stale_pass_count == 0
            and ec_sql == ec_ro
            and ec_sql["verified_positive_outcomes"] == 0,
            f"CACHE_VERSION={CACHE_VERSION} rebuilt={rebuilt_ver} stale_pass={stale_pass_count} ec={ec_sql}",
        )

        # =====================================================================
        # INTERVENTION B (B01-B16)
        # =====================================================================
        fh = base / "fake_home"
        (fh / ".ai-work-architect").mkdir(parents=True)
        sentinel_file = fh / "sentinel.txt"
        sentinel_file.write_text("do-not-touch", encoding="utf-8")

        clean_env = {
            k: v for k, v in os.environ.items()
            if k not in {ENV_CONFIG_PATH, ENV_ISOLATED_ROOT, "AWA_VAULT_ROOT", "AWA_DEVICE_ID", "AWA_ENVIRONMENT_ID"}
        }
        clean_env["HOME"] = str(fh)
        clean_env["USERPROFILE"] = str(fh)

        def _make_iso_box(sub: str, *, relative_iso: bool = False):
            box = base / sub
            box.mkdir(parents=True, exist_ok=True)
            cfg_p = box / "cfg.json"
            v_int = box / "vault"
            c_int = box / "cache.sqlite"
            cfg_p.write_text(json.dumps({
                "schema_version": "0.4",
                "mode": "LOCAL",
                "vault_root": str(v_int),
                "cache_db": str(c_int),
                "device_id": "iso-dev",
                "environment_id": "iso-env",
                "shared_provider": None,
                "isolated_root": "." if relative_iso else str(box),
            }), encoding="utf-8")
            return box, cfg_p, v_int, c_int

        def _run_cli(args_list: List[str], *, env_extra: Dict[str, str] | None = None, cwd: Path = base):
            e = dict(clean_env)
            if env_extra:
                e.update(env_extra)
            return subprocess.run(CLI + args_list, env=e, cwd=str(cwd), capture_output=True, text=True)

        ext_vault = base / "ext_root" / "ext_vault"
        ext_cache = base / "ext_root" / "ext_cache.sqlite"

        # B01: init-local, --config iso_cfg, external vault -> reject, cfg unchanged, ext_vault absent
        _, cfg_b1, _, _ = _make_iso_box("box_b1")
        b1_bytes = cfg_b1.read_bytes()
        p_b1 = _run_cli(["--config", str(cfg_b1), "init-local", "--device-id", "d1", "--environment-id", "e1", "--vault", str(ext_vault)])
        record(
            results, "B01",
            p_b1.returncode == 2 and cfg_b1.read_bytes() == b1_bytes and not ext_vault.exists(),
            f"rc={p_b1.returncode} ext_exists={ext_vault.exists()} err={p_b1.stderr.strip()}",
        )

        # B02: init-shared, --config iso_cfg, external vault -> reject, cfg unchanged, ext_vault absent
        p_b2 = _run_cli(["--config", str(cfg_b1), "init-shared", "--provider", "google_drive", "--device-id", "d1", "--environment-id", "e1", "--vault", str(ext_vault)])
        record(
            results, "B02",
            p_b2.returncode == 2 and cfg_b1.read_bytes() == b1_bytes and not ext_vault.exists(),
            f"rc={p_b2.returncode} ext_exists={ext_vault.exists()} err={p_b2.stderr.strip()}",
        )

        # B03: init-local, AWA_CONFIG_PATH=iso_cfg, external vault -> reject, cfg unchanged
        p_b3 = _run_cli(["init-local", "--device-id", "d1", "--environment-id", "e1", "--vault", str(ext_vault)],
                        env_extra={ENV_CONFIG_PATH: str(cfg_b1)})
        record(
            results, "B03",
            p_b3.returncode == 2 and cfg_b1.read_bytes() == b1_bytes and not ext_vault.exists(),
            f"rc={p_b3.returncode} err={p_b3.stderr.strip()}",
        )

        # B04: init-shared, AWA_CONFIG_PATH=iso_cfg, external vault -> reject, cfg unchanged
        p_b4 = _run_cli(["init-shared", "--provider", "google_drive", "--device-id", "d1", "--environment-id", "e1", "--vault", str(ext_vault)],
                        env_extra={ENV_CONFIG_PATH: str(cfg_b1)})
        record(
            results, "B04",
            p_b4.returncode == 2 and cfg_b1.read_bytes() == b1_bytes and not ext_vault.exists(),
            f"rc={p_b4.returncode} err={p_b4.stderr.strip()}",
        )

        # B05: iso cfg, internal vault, external cache-db -> reject, cfg unchanged, ext_cache absent
        box_b5, cfg_b5, v_b5, _ = _make_iso_box("box_b5")
        b5_bytes = cfg_b5.read_bytes()
        p_b5 = _run_cli(["--config", str(cfg_b5), "init-local", "--device-id", "d5", "--environment-id", "e5",
                         "--vault", str(v_b5), "--cache-db", str(ext_cache)])
        record(
            results, "B05",
            p_b5.returncode == 2 and cfg_b5.read_bytes() == b5_bytes and not ext_cache.exists(),
            f"rc={p_b5.returncode} ext_cache={ext_cache.exists()} err={p_b5.stderr.strip()}",
        )

        # B06: existing iso_cfg + widening override (--isolated-root parent OR AWA_ISOLATED_ROOT=parent) -> reject
        p_b6_cli = _run_cli(["--config", str(cfg_b1), "--isolated-root", str(base), "init-local",
                             "--device-id", "d1", "--environment-id", "e1", "--vault", str(box_b5 / "vault")])
        p_b6_env = _run_cli(["--config", str(cfg_b1), "init-local", "--device-id", "d1", "--environment-id", "e1", "--vault", str(box_b5 / "vault")],
                            env_extra={ENV_ISOLATED_ROOT: str(base)})
        record(
            results, "B06",
            p_b6_cli.returncode == 2 and p_b6_env.returncode == 2 and cfg_b1.read_bytes() == b1_bytes,
            f"cli={p_b6_cli.returncode} env={p_b6_env.returncode}",
        )

        # B07: init-local wholly inside perimeter -> PASS & preserves isolated_root
        box_b7, cfg_b7, v_b7_orig, _ = _make_iso_box("box_b7")
        v_b7_new = box_b7 / "vault_new"
        p_b7 = _run_cli(["--config", str(cfg_b7), "init-local", "--device-id", "d7", "--environment-id", "e7", "--vault", str(v_b7_new)])
        j_b7 = json.loads(p_b7.stdout) if p_b7.returncode == 0 else {}
        cfg_b7_raw = json.loads(cfg_b7.read_text(encoding="utf-8"))
        record(
            results, "B07",
            p_b7.returncode == 0 and j_b7.get("isolation_mode") == "ISOLATED"
            and Path(cfg_b7_raw.get("isolated_root", "")).resolve() == box_b7.resolve(),
            f"rc={p_b7.returncode} cfg={cfg_b7_raw}",
        )

        # B08: init-shared wholly inside perimeter -> PASS & preserves isolated_root
        box_b8, cfg_b8, _, _ = _make_iso_box("box_b8")
        v_b8_new = box_b8 / "shared_vault"
        p_b8 = _run_cli(["--config", str(cfg_b8), "init-shared", "--provider", "google_drive",
                         "--device-id", "d8", "--environment-id", "e8", "--vault", str(v_b8_new)])
        cfg_b8_raw = json.loads(cfg_b8.read_text(encoding="utf-8"))
        record(
            results, "B08",
            p_b8.returncode == 0 and cfg_b8_raw.get("mode") == "SHARED_GOOGLE_DRIVE"
            and Path(cfg_b8_raw.get("isolated_root", "")).resolve() == box_b8.resolve(),
            f"rc={p_b8.returncode} cfg={cfg_b8_raw}",
        )

        # B09: Re-initialization inside perimeter retains isolated_root and enforces perimeter afterward
        p_b9_reinit = _run_cli(["--config", str(cfg_b7), "init-local", "--device-id", "d7b", "--environment-id", "e7b",
                                "--vault", str(box_b7 / "vault_reinit")])
        p_b9_stat = _run_cli(["--config", str(cfg_b7), "status"])
        j_b9 = json.loads(p_b9_stat.stdout) if p_b9_stat.returncode == 0 else {}
        p_b9_ro_ext = _run_cli(["--config", str(cfg_b7), "--read-only", "--vault", str(ext_vault), "status"])
        record(
            results, "B09",
            p_b9_reinit.returncode == 0 and p_b9_stat.returncode == 0
            and j_b9.get("isolation_mode") == "ISOLATED" and j_b9.get("perimeter_enforced") is True
            and p_b9_ro_ext.returncode == 2,
            f"re={p_b9_reinit.returncode} stat={j_b9.get('isolation_mode')} ext_ro={p_b9_ro_ext.returncode}",
        )

        # B10: Ordinary config without isolated_root + init-shared targeting external shared Vault -> PASS
        ord_dir = base / "ord_cfg_dir"
        ord_dir.mkdir()
        ord_cfg = ord_dir / "cfg.json"
        ord_shared_vault = base / "shared_drive_vault"
        ord_cfg.write_text(json.dumps({
            "schema_version": "0.4", "mode": "LOCAL",
            "vault_root": str(ord_dir / "local_v"), "cache_db": str(ord_dir / "local_c.sqlite"),
            "device_id": "do", "environment_id": "eo", "shared_provider": None,
        }), encoding="utf-8")
        p_b10 = _run_cli(["--config", str(ord_cfg), "init-shared", "--provider", "google_drive",
                          "--device-id", "do", "--environment-id", "eo", "--vault", str(ord_shared_vault)])
        j_b10 = json.loads(p_b10.stdout) if p_b10.returncode == 0 else {}
        record(
            results, "B10",
            p_b10.returncode == 0 and j_b10.get("isolation_mode") == "ORDINARY"
            and j_b10.get("mode") == "SHARED_GOOGLE_DRIVE"
            and Path(j_b10.get("vault_root", "")).resolve() == ord_shared_vault.resolve(),
            f"rc={p_b10.returncode} err={p_b10.stderr}",
        )

        # B11: First-time init-local when config file does not yet exist -> PASS
        fresh_dir = base / "fresh_init"
        fresh_cfg = fresh_dir / "new_cfg.json"
        p_b11 = _run_cli(["--config", str(fresh_cfg), "init-local", "--device-id", "df", "--environment-id", "ef"])
        record(results, "B11", p_b11.returncode == 0 and fresh_cfg.exists(), f"rc={p_b11.returncode} err={p_b11.stderr}")

        # B12: Existing malformed JSON & non-dict JSON configs refuse init cleanly without overwrite
        mal_dir = base / "malformed"
        mal_dir.mkdir()
        bad_cfg = mal_dir / "bad.json"
        bad_cfg.write_text("{corrupt-json", encoding="utf-8")
        bad_bytes = bad_cfg.read_bytes()
        list_cfg = mal_dir / "list.json"
        list_cfg.write_text("[1, 2, 3]", encoding="utf-8")
        list_bytes = list_cfg.read_bytes()
        p_b12a = _run_cli(["--config", str(bad_cfg), "init-local", "--device-id", "dm", "--environment-id", "em", "--vault", str(mal_dir / "v1")])
        p_b12b = _run_cli(["--config", str(list_cfg), "init-shared", "--provider", "google_drive", "--device-id", "dm", "--environment-id", "em", "--vault", str(mal_dir / "v2")])
        record(
            results, "B12",
            p_b12a.returncode == 2 and p_b12b.returncode == 2
            and bad_cfg.read_bytes() == bad_bytes and list_cfg.read_bytes() == list_bytes,
            f"bad={p_b12a.returncode} list={p_b12b.returncode}",
        )

        # B13: Read-only access on isolated Vault after reinit + external rejection -> zero regressions
        p_b13_in = _run_cli(["--config", str(cfg_b7), "--read-only", "--vault", str(box_b7 / "vault_reinit"), "status"])
        p_b13_out = _run_cli(["--config", str(cfg_b7), "--read-only", "--vault", str(ext_vault), "status"])
        record(results, "B13", p_b13_in.returncode == 0 and p_b13_out.returncode == 2, f"in={p_b13_in.returncode} out={p_b13_out.returncode}")

        # B14: Explicit --isolated-root narrowing + relative paths + relative isolated_root="." in config
        sub_b7 = box_b7 / "sub_narrow"
        sub_b7.mkdir()
        p_b14_narrow = _run_cli(["--config", str(cfg_b7), "--isolated-root", str(sub_b7),
                                 "init-local", "--device-id", "dn", "--environment-id", "en", "--vault", str(box_b7 / "outside_sub")])
        box_rel, cfg_rel, _, _ = _make_iso_box("box_rel", relative_iso=True)
        p_b14_rel_in = _run_cli(["--config", str(cfg_rel), "init-local", "--device-id", "dr", "--environment-id", "er", "--vault", "rel_vault"], cwd=box_rel)
        p_b14_rel_out = _run_cli(["--config", str(cfg_rel), "init-local", "--device-id", "dr", "--environment-id", "er", "--vault", "../escape_v"], cwd=box_rel)
        record(
            results, "B14",
            p_b14_narrow.returncode == 2 and p_b14_rel_in.returncode == 0 and p_b14_rel_out.returncode == 2,
            f"narrow_out={p_b14_narrow.returncode} rel_in={p_b14_rel_in.returncode} rel_out={p_b14_rel_out.returncode}",
        )

        # B15_SAVE_DIRECT: Direct AWAConfig.save() rejects external target even with isolated_root=None and preserves isolated_root on internal save
        box_d, cfg_d, _, _ = _make_iso_box("box_direct_save")
        d_bytes = cfg_d.read_bytes()
        direct_ext_threw = False
        try:
            AWAConfig(
                mode="LOCAL", vault_root=str(ext_vault), device_id="dx", environment_id="ex",
                config_path=cfg_d, isolated_root=None,
            ).save()
        except IsolationViolationError:
            direct_ext_threw = True
        ext_unchanged = (cfg_d.read_bytes() == d_bytes) and not ext_vault.exists()
        AWAConfig(
            mode="LOCAL", vault_root=str(box_d / "vault2"), device_id="dx", environment_id="ex",
            config_path=cfg_d, isolated_root=None,
        ).save()
        cfg_d_after = json.loads(cfg_d.read_text(encoding="utf-8"))
        iso_preserved_on_internal_save = (
            cfg_d_after.get("isolated_root") is not None
            and Path(cfg_d_after["isolated_root"]).resolve() == box_d.resolve()
        )
        record(
            results, "B15_SAVE_DIRECT",
            direct_ext_threw and ext_unchanged and iso_preserved_on_internal_save,
            f"ext_threw={direct_ext_threw} ext_unchanged={ext_unchanged} iso_preserved={iso_preserved_on_internal_save}",
        )

        # B16_AUDIT_HOOK_AND_SHA: sys.addaudithook + SHA-256 tree invariance on init rejection
        box_aud, cfg_aud, _, _ = _make_iso_box("box_audit")
        ext_aud_dir = base / "ext_audit_target"
        ext_aud_dir.mkdir()
        ext_aud_vault = ext_aud_dir / "vault"
        snap_before = {
            "iso": _snapshot_tree(box_aud),
            "ext": _snapshot_tree(ext_aud_dir),
            "home": _snapshot_tree(fh),
        }
        touched: List[str] = []
        hook_active = [False]
        ext_norm = str(ext_aud_dir.resolve()).lower()
        home_norm = str(fh.resolve()).lower()

        def _audit(event: str, args: tuple) -> None:
            if not hook_active[0]:
                return
            if event in {"open", "os.mkdir", "os.listdir", "os.scandir", "os.stat", "sqlite3.connect"} and args:
                p_str = str(args[0]).lower()
                if ext_norm in p_str or home_norm in p_str:
                    touched.append(f"{event}:{args[0]}")

        sys.addaudithook(_audit)
        saved_env = dict(os.environ)
        rc_aud = None
        try:
            for k in (ENV_CONFIG_PATH, ENV_ISOLATED_ROOT):
                os.environ.pop(k, None)
            os.environ["HOME"] = str(fh)
            os.environ["USERPROFILE"] = str(fh)
            hook_active[0] = True
            buf = io.StringIO()
            try:
                parsed = awa_cli.parser().parse_args([
                    "--config", str(cfg_aud), "init-local",
                    "--device-id", "da", "--environment-id", "ea", "--vault", str(ext_aud_vault),
                ])
                with redirect_stdout(buf):
                    awa_cli.run(parsed)
            except (IsolationViolationError, SystemExit):
                rc_aud = 2
            hook_active[0] = False
        finally:
            hook_active[0] = False
            os.environ.clear()
            os.environ.update(saved_env)

        snap_after = {
            "iso": _snapshot_tree(box_aud),
            "ext": _snapshot_tree(ext_aud_dir),
            "home": _snapshot_tree(fh),
        }
        record(
            results, "B16_AUDIT_HOOK_AND_SHA",
            rc_aud == 2 and len(touched) == 0 and snap_before == snap_after,
            f"rc={rc_aud} touched={touched} snap_eq={snap_before == snap_after}",
        )

    return results


def main() -> None:
    res = run_all_checks()
    if "--report-json" in sys.argv:
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return
    failed = [r for r in res if not r["ok"]]
    if failed:
        ids = [r["id"] for r in failed]
        raise AssertionError(
            f"Failed {len(failed)}/{len(res)} Block A final closure checks: {ids}\n"
            + "\n".join(f"{r['id']}: {r['detail']}" for r in failed[:15])
        )
    print(f"AWA v{VERSION} RC4 Block A final closure test ({len(res)} checks A01-A10, B01-B16): PASS")


if __name__ == "__main__":
    main()
