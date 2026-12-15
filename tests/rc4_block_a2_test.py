#!/usr/bin/env python3
"""Deterministic regression suite for RC4 Block A.2 covering all 65 mandatory cases:
A01-A16 (Technical verification trust boundary & structured negative/boolean/mixed evidence)
B01-B16 (Artifact version & delivery identity, version state resets, no stale inheritance)
C01-C15 (Preservation of confirmed human acceptance across neutral/behavioral feedback & precedence rules)
D01-D18 (Config-defined isolated_root enforcement on --read-only --vault & compatible perimeter narrowing)
"""
from __future__ import annotations
import sys
sys.dont_write_bytecode = True

import hashlib
import io
import json
import os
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
    _evaluate_acceptance_state,
    _evaluate_technical_verification,
    new_ulid,
)

CLI = [sys.executable, "-B", str(SCRIPTS / "awa_cli.py")]
TS1 = "2026-12-14T10:00:00Z"
TS2 = "2026-12-14T10:05:00Z"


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
    """Simulated external human-acceptance trust-boundary verifier."""
    acc = ctx.get("acceptance") or {}
    return bool(
        acc.get("provenance") in {"runtime_attested", "dedicated_human_mechanism"}
        and acc.get("attested_by") == "sim_host_approval_channel"
        and acc.get("confirmed_after_delivery") is True
        and acc.get("pertinent_to_result") is True
        and acc.get("actor_type") != "model"
    )


def _sim_tech_verifier(tv: Dict[str, Any]) -> bool:
    """Simulated external technical-verification independence verifier."""
    return bool(
        isinstance(tv, dict)
        and tv.get("externally_verified") is True
        and tv.get("verifier_id") == "sim_ext_verifier"
        and tv.get("method") in {"deterministic", "independent_agent", "human"}
    )


def _new_vault(base: Path, name: str, *, acceptance_verifier=None, verification_verifier=None) -> tuple[AWAConfig, AWAVault]:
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
    kwargs: Dict[str, Any] = {}
    if acceptance_verifier is not None:
        kwargs["acceptance_verifier"] = acceptance_verifier
    if verification_verifier is not None:
        kwargs["verification_verifier"] = verification_verifier
    return cfg, AWAVault(cfg, **kwargs)


def _start_plan(v: AWAVault, *, project_id: str = "p", task_family: str = "analysis", plan_id: str = "P1") -> str:
    rid = v.start_run(project_id=project_id, task_family=task_family, description="block a2 test")["run_id"]
    v.recommend(rid, {
        "plan_id": plan_id,
        "reconciliation_level": "STEP_RECONCILED",
        "planned_steps": [{"step_id": "S1", "planned_units": {"logical_units": 10}}],
    })
    return rid


def _exec_step(v: AWAVault, rid: str, *, plan_id: str = "P1", **extra: Any) -> Dict[str, Any]:
    pl: Dict[str, Any] = {
        "reconciles_plan_id": plan_id,
        "reconciliation_level": "STEP_RECONCILED",
        "execution_status": extra.pop("execution_status", "COMPLETED"),
        "executed_units": [{
            "exec_id": extra.pop("exec_id", "E1"),
            "linked_step_ids": ["S1"],
            "relation_to_plan": "1:1",
            "actual_units": {"logical_units": 10, "delivered_units": 10, "batches_executed": 1},
        }],
    }
    pl.update(extra)
    return v.record_execution(rid, pl)


def _delivered_v1(v: AWAVault, rid: str, *, delivery_id: str | None = "D1",
                  artifact_version: str | None = None, tv: Dict[str, Any] | None = None) -> None:
    kwargs: Dict[str, Any] = {
        "output_produced": True,
        "delivery_status": "DELIVERED",
        "delivered_at": TS1,
    }
    if delivery_id is not None:
        kwargs["delivery_id"] = delivery_id
    if artifact_version is not None:
        kwargs["artifact_version"] = artifact_version
    if tv is not None:
        kwargs["technical_verification"] = tv
    _exec_step(v, rid, **kwargs)


def _ro_run(cfg: AWAConfig, rid: str, *, acceptance_verifier=None, verification_verifier=None) -> Dict[str, Any]:
    kwargs: Dict[str, Any] = {}
    if acceptance_verifier is not None:
        kwargs["acceptance_verifier"] = acceptance_verifier
    if verification_verifier is not None:
        kwargs["verification_verifier"] = verification_verifier
    ro = ReadOnlyVaultReader(
        vault_root=Path(cfg.vault_root),
        device_id=cfg.device_id,
        environment_id=cfg.environment_id,
        isolated_root=cfg.effective_isolated_root(),
        config_path=Path(cfg.config_path),
        **kwargs,
    )
    qc = ro.query_context(limit=50)
    matches = [r for r in qc["relevant_runs"] if r["run_id"] == rid]
    return matches[0] if matches else {}


def run_all_checks() -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    with tempfile.TemporaryDirectory() as td:
        base = Path(td).resolve()

        # =====================================================================
        # GROUP A (A01-A16): Technical verification trust boundary & negative evidence
        # =====================================================================

        # A01: externally_verified=True alone -> independent=False, not externally_attested
        a01 = _evaluate_technical_verification({
            "status": "PASSED", "method": "deterministic", "subject": "check",
            "exit_code": 0, "externally_verified": True,
        })
        record(
            results, "A01",
            a01.get("independent") is False
            and a01.get("verification_trust_boundary") != "externally_attested"
            and a01.get("claimed_externally_verified") is True,
            str(a01),
        )

        # A02: externally_verified=True with corroborated evidence still keeps valid technical support
        record(
            results, "A02",
            a01.get("status") == "PASSED"
            and a01.get("verified") is True
            and a01.get("evidence_supported") is True
            and a01.get("independent") is False
            and a01.get("verification_trust_boundary") == "caller_supplied_evidence",
            str(a01),
        )

        # A03: valid deterministic verification with exit_code=0
        a03 = _evaluate_technical_verification({
            "status": "PASSED", "method": "deterministic", "subject": "pytest", "exit_code": 0,
        })
        record(
            results, "A03",
            a03.get("status") == "PASSED" and a03.get("verified") is True
            and a03.get("evidence_supported") is True and a03.get("independent") is False,
            str(a03),
        )

        # A04: exit_code=1 with claimed PASSED -> FAILED, verified=False
        a04 = _evaluate_technical_verification({
            "status": "PASSED", "method": "deterministic", "subject": "check", "exit_code": 1,
        })
        record(
            results, "A04",
            a04.get("status") == "FAILED" and a04.get("verified") is False and a04.get("evidence_supported") is False,
            str(a04),
        )

        # A05: exit_code=False (bool) NEVER treated as 0
        a05 = _evaluate_technical_verification({
            "status": "PASSED", "method": "deterministic", "subject": "check", "exit_code": False,
        })
        record(
            results, "A05",
            a05.get("verified") is False and a05.get("status") != "PASSED"
            and "invalid_boolean_exit_code" in (a05.get("limits") or []),
            str(a05),
        )

        # A06: exit_code=True (bool) invalid
        a06 = _evaluate_technical_verification({
            "status": "PASSED", "method": "deterministic", "subject": "check", "exit_code": True,
        })
        record(
            results, "A06",
            a06.get("verified") is False and a06.get("status") != "PASSED"
            and "invalid_boolean_exit_code" in (a06.get("limits") or []),
            str(a06),
        )

        # A07: results=[{"passed": False}] with claimed PASSED -> FAILED, verified=False
        a07 = _evaluate_technical_verification({
            "status": "PASSED", "method": "deterministic", "subject": "check",
            "results": [{"passed": False}],
        })
        record(
            results, "A07",
            a07.get("status") == "FAILED" and a07.get("verified") is False and a07.get("evidence_supported") is False,
            str(a07),
        )

        # A08: results=[{"passed": True}] with status PASSED -> PASSED, verified=True
        a08 = _evaluate_technical_verification({
            "status": "PASSED", "method": "deterministic", "subject": "check",
            "results": [{"passed": True}],
        })
        record(
            results, "A08",
            a08.get("status") == "PASSED" and a08.get("verified") is True and a08.get("evidence_supported") is True,
            str(a08),
        )

        # A09: mixed results=[{"passed": True}, {"passed": False}] -> PARTIAL, verified=False, failures kept visible
        a09 = _evaluate_technical_verification({
            "status": "PASSED", "method": "deterministic", "subject": "check",
            "results": [{"passed": True}, {"passed": False}],
        })
        record(
            results, "A09",
            a09.get("status") == "PARTIAL" and a09.get("verified") is False
            and a09.get("failed_count") == 1 and a09.get("passed_count") == 1,
            str(a09),
        )

        # A10: exit_code=0 combined with negative results=[{"passed": False}] -> FAILED, verified=False
        a10 = _evaluate_technical_verification({
            "status": "PASSED", "method": "deterministic", "subject": "check",
            "exit_code": 0, "results": [{"passed": False}],
        })
        record(
            results, "A10",
            a10.get("status") == "FAILED" and a10.get("verified") is False,
            str(a10),
        )

        # A11: exit_code=1 combined with positive results=[{"passed": True}] -> FAILED, verified=False
        a11 = _evaluate_technical_verification({
            "status": "PASSED", "method": "deterministic", "subject": "check",
            "exit_code": 1, "results": [{"passed": True}],
        })
        record(
            results, "A11",
            a11.get("status") == "FAILED" and a11.get("verified") is False,
            str(a11),
        )

        # A12: non-empty uninterpretable list results=[{"note": "done"}] -> not PASSED / not verified
        a12 = _evaluate_technical_verification({
            "status": "PASSED", "method": "deterministic", "subject": "check",
            "results": [{"note": "done"}],
        })
        record(
            results, "A12",
            a12.get("verified") is False and a12.get("status") == "REPORTED_UNVERIFIABLE"
            and a12.get("evidence_supported") is False,
            str(a12),
        )

        # A13: insufficient/missing evidence
        a13_ins = _evaluate_technical_verification({"status": "PASSED", "method": "deterministic", "subject": "check"})
        a13_none = _evaluate_technical_verification(None)
        record(
            results, "A13",
            a13_ins.get("status") == "REPORTED_UNVERIFIABLE" and a13_ins.get("verified") is False
            and a13_none.get("status") == "UNAVAILABLE" and a13_none.get("verified") is False,
            f"ins={a13_ins} none={a13_none}",
        )

        # A14: simulated external verification_verifier on AWAVault & ReadOnlyVaultReader
        try:
            cfg_a14, va14 = _new_vault(base, "a14", verification_verifier=_sim_tech_verifier)
            rid_a14 = _start_plan(va14)
            _delivered_v1(va14, rid_a14, tv={
                "status": "PASSED", "method": "independent_agent", "subject": "audit",
                "exit_code": 0, "externally_verified": True, "verifier_id": "sim_ext_verifier",
            })
            va14.close_run(rid_a14, outcome="OUTCOME_UNKNOWN", notes="tech attested")
            q_a14 = [r for r in va14.query_context(limit=10)["relevant_runs"] if r["run_id"] == rid_a14][0]
            ro_a14 = _ro_run(cfg_a14, rid_a14, verification_verifier=_sim_tech_verifier)
            ro_no_ver = _ro_run(cfg_a14, rid_a14, verification_verifier=None)
            va14.close()
            record(
                results, "A14",
                q_a14["technical_verification"]["independent"] is True
                and q_a14["technical_verification"]["verification_trust_boundary"] == "externally_attested"
                and ro_a14["technical_verification"]["independent"] is True
                and ro_no_ver["technical_verification"]["independent"] is False,
                f"sql={q_a14['technical_verification']} ro_no={ro_no_ver['technical_verification']}",
            )
        except Exception as exc:
            record(results, "A14", False, f"{type(exc).__name__}: {exc}")

        # A15: contradictory negative / mixed checks never promoted across runs or lessons
        cfg_a15, va15 = _new_vault(base, "a15", acceptance_verifier=_sim_acc_verifier)
        rid_a15 = _start_plan(va15, task_family="neg_check")
        _delivered_v1(va15, rid_a15, tv={
            "status": "PASSED", "method": "deterministic", "subject": "check",
            "exit_code": 1, "results": [{"passed": False}],
        })
        va15.close_run(
            rid_a15, outcome="FIRST_PASS_ACCEPTED",
            acceptance={"provenance": "runtime_attested", "attested_by": "sim_host_approval_channel",
                        "confirmed_after_delivery": True, "pertinent_to_result": True, "actor_type": "human"},
        )
        va15.observe_pattern(
            pattern_id="pat.neg", version="1.0", task_family="neg_check", outcome="VALIDATED",
            technical_verification={"status": "PASSED", "method": "deterministic", "subject": "check",
                                    "exit_code": 1, "results": [{"passed": False}]},
        )
        va15.observe_skill(
            skill_id="sk.mixed", version="1.0", task_family="neg_check", outcome="VALIDATED",
            technical_verification={"status": "PASSED", "method": "deterministic", "subject": "check",
                                    "results": [{"passed": True}, {"passed": False}]},
        )
        va15.observe_capability(
            resource_id="res.neg", task_family="neg_check", capability="check_tool", assessment="SUITABLE",
            confidence="HIGH", evidence_type="measured",
            technical_verification={"status": "PASSED", "method": "deterministic", "subject": "check", "exit_code": False},
        )
        qc15 = va15.query_context(task_family="neg_check", limit=10)
        ro15 = _ro_run(cfg_a15, rid_a15, acceptance_verifier=_sim_acc_verifier)
        va15.close()
        r15 = qc15["relevant_runs"][0]
        pat15 = qc15["pattern_observations"][0]
        sk15 = qc15["skill_observations"][0]
        cap15 = qc15["resource_observations"][0]
        el15 = [e for e in qc15["environment_lessons"] if e.get("fast_path_eligible")]
        ec15 = qc15["evaluative_run_counts"]
        record(
            results, "A15",
            r15["technical_status"] == "FAILED" and ro15["technical_status"] == "FAILED"
            and r15["technical_verification"]["verified"] is False
            and ec15["verified_positive_outcomes"] == 0
            and pat15["technical_verified"] is False and sk15["technical_verified"] is False
            and cap15["technical_verified"] is False and len(el15) == 0,
            f"ec={ec15} pat={pat15['technical_verification']} cap={cap15['technical_verification']}",
        )

        # A16: Legacy 0.7.1 event compatibility preserved
        cfg_a16, va16 = _new_vault(base, "a16")
        try:
            leg_rid = f"R_{new_ulid()}"
            va16.write_event("run.started", run_id=leg_rid, project_id="p", task_family="legacy",
                             occurred_at="2026-12-01T10:00:00Z", payload={"description": "old"}, architect_version="0.7.1")
            va16.write_event("run.closed", run_id=leg_rid, project_id="p", task_family="legacy",
                             occurred_at="2026-12-01T10:05:00Z", payload={"outcome": "FIRST_PASS_ACCEPTED"}, architect_version="0.7.1")
            va16.rebuild_cache()
            qc16 = va16.query_context(task_family="legacy", limit=10)
        finally:
            va16.close()
        r16 = qc16["relevant_runs"][0]
        ec16 = qc16["evaluative_run_counts"]
        record(
            results, "A16",
            r16["acceptance_status"] in {"UNVERIFIED_OR_LEGACY", "HISTORICAL_UNVERIFIED_ACCEPTANCE"}
            and r16["human_acceptance_confirmed"] is False
            and ec16["verified_positive_outcomes"] == 0
            and ec16["historical_unverified_positive_outcomes"] == 1,
            f"r={r16['acceptance_status']} ec={ec16}",
        )

        # =====================================================================
        # GROUP B (B01-B16): Artifact version & delivery identity
        # =====================================================================

        # B01: same delivery_id, different artifact_version v1 -> v2 -> version=2, tv STALE_PRIOR_DELIVERY
        cfg_b1, vb1 = _new_vault(base, "b01")
        rb1 = _start_plan(vb1)
        _delivered_v1(vb1, rb1, delivery_id="package", artifact_version="v1",
                      tv={"status": "PASSED", "method": "deterministic", "subject": "chk", "exit_code": 0})
        _exec_step(vb1, rb1, output_produced=True, delivery_id="package", artifact_version="v2")
        vb1.close_run(rb1, outcome="OUTCOME_UNKNOWN", notes="v2 produced")
        qb1 = [r for r in vb1.query_context(limit=10)["relevant_runs"] if r["run_id"] == rb1][0]
        vb1.close()
        record(
            results, "B01",
            qb1["delivery_version"] == 2
            and qb1["technical_verification"].get("artifact_version") == "v2"
            and qb1["technical_status"] == "STALE_PRIOR_DELIVERY"
            and qb1["technical_verification"]["verified"] is False,
            str(qb1),
        )

        # B02: same delivery_id, same artifact_version repeated -> version stays 1, check preserved
        cfg_b2, vb2 = _new_vault(base, "b02")
        rb2 = _start_plan(vb2)
        _delivered_v1(vb2, rb2, delivery_id="package", artifact_version="v1",
                      tv={"status": "PASSED", "method": "deterministic", "subject": "chk", "exit_code": 0})
        vb2.record_feedback(rb2, outcome="OUTCOME_UNKNOWN", delivery_id="package", artifact_version="v1", notes="re-checked same")
        qb2 = [r for r in vb2.query_context(limit=10)["relevant_runs"] if r["run_id"] == rb2][0]
        vb2.close()
        record(
            results, "B02",
            qb2["delivery_version"] == 1 and qb2["technical_status"] == "PASSED"
            and qb2["technical_verification"]["verified"] is True,
            str(qb2),
        )

        # B03: different delivery_id without artifact_version -> version=2, check invalidated
        cfg_b3, vb3 = _new_vault(base, "b03")
        rb3 = _start_plan(vb3)
        _delivered_v1(vb3, rb3, delivery_id="d1", tv={"status": "PASSED", "method": "deterministic", "subject": "c", "exit_code": 0})
        _exec_step(vb3, rb3, output_produced=True, delivery_id="d2")
        qb3 = [r for r in vb3.query_context(limit=10)["relevant_runs"] if r["run_id"] == rb3][0]
        vb3.close()
        record(results, "B03", qb3["delivery_version"] == 2 and qb3["technical_status"] == "STALE_PRIOR_DELIVERY", str(qb3))

        # B04: different artifact_version without delivery_id -> version=2, check invalidated
        cfg_b4, vb4 = _new_vault(base, "b04")
        rb4 = _start_plan(vb4)
        _delivered_v1(vb4, rb4, delivery_id=None, artifact_version="v1",
                      tv={"status": "PASSED", "method": "deterministic", "subject": "c", "exit_code": 0})
        _exec_step(vb4, rb4, output_produced=True, artifact_version="v2")
        qb4 = [r for r in vb4.query_context(limit=10)["relevant_runs"] if r["run_id"] == rb4][0]
        vb4.close()
        record(results, "B04", qb4["delivery_version"] == 2 and qb4["technical_status"] == "STALE_PRIOR_DELIVERY", str(qb4))

        # B05: explicit new_delivery=True -> version=2, check invalidated
        cfg_b5, vb5 = _new_vault(base, "b05")
        rb5 = _start_plan(vb5)
        _delivered_v1(vb5, rb5, delivery_id="pkg", artifact_version="v1",
                      tv={"status": "PASSED", "method": "deterministic", "subject": "c", "exit_code": 0})
        _exec_step(vb5, rb5, output_produced=True, new_delivery=True, delivery_id="pkg", artifact_version="v1")
        qb5 = [r for r in vb5.query_context(limit=10)["relevant_runs"] if r["run_id"] == rb5][0]
        vb5.close()
        record(results, "B05", qb5["delivery_version"] == 2 and qb5["technical_status"] == "STALE_PRIOR_DELIVERY", str(qb5))

        # B06: new version with output_produced=True and NO delivery_status -> output=PRODUCED, delivery=UNKNOWN
        record(
            results, "B06",
            qb1["output_status"] == "PRODUCED" and qb1["delivery_status"] == "UNKNOWN"
            and qb1["technical_status"] == "STALE_PRIOR_DELIVERY",
            f"out={qb1['output_status']} deliv={qb1['delivery_status']} tv={qb1['technical_status']}",
        )

        # B07: new version partially produced -> output=PARTIAL, delivery=UNKNOWN
        cfg_b7, vb7 = _new_vault(base, "b07")
        rb7 = _start_plan(vb7)
        _delivered_v1(vb7, rb7, delivery_id="pkg", artifact_version="v1",
                      tv={"status": "PASSED", "method": "deterministic", "subject": "c", "exit_code": 0})
        _exec_step(vb7, rb7, execution_status="PARTIAL", delivery_id="pkg", artifact_version="v2")
        qb7 = [r for r in vb7.query_context(limit=10)["relevant_runs"] if r["run_id"] == rb7][0]
        vb7.close()
        record(results, "B07", qb7["output_status"] == "PARTIAL" and qb7["delivery_status"] == "UNKNOWN", str(qb7))

        # B08: new version not produced (output_produced=False) -> output=NOT_PRODUCED, delivery=NOT_PRODUCED
        cfg_b8, vb8 = _new_vault(base, "b08")
        rb8 = _start_plan(vb8)
        _delivered_v1(vb8, rb8, delivery_id="pkg", artifact_version="v1",
                      tv={"status": "PASSED", "method": "deterministic", "subject": "c", "exit_code": 0})
        _exec_step(vb8, rb8, execution_status="FAILED", output_produced=False, delivery_id="pkg", artifact_version="v2")
        qb8 = [r for r in vb8.query_context(limit=10)["relevant_runs"] if r["run_id"] == rb8][0]
        vb8.close()
        record(results, "B08", qb8["output_status"] == "NOT_PRODUCED" and qb8["delivery_status"] == "NOT_PRODUCED", str(qb8))

        # B09: new version delivered WITHOUT new verification -> delivery=DELIVERED, technical=STALE_PRIOR_DELIVERY
        cfg_b9, vb9 = _new_vault(base, "b09")
        rb9 = _start_plan(vb9)
        _delivered_v1(vb9, rb9, delivery_id="pkg", artifact_version="v1",
                      tv={"status": "PASSED", "method": "deterministic", "subject": "c", "exit_code": 0})
        _exec_step(vb9, rb9, output_produced=True, delivery_status="DELIVERED", delivered_at=TS2,
                   delivery_id="pkg", artifact_version="v2")
        qb9 = [r for r in vb9.query_context(limit=10)["relevant_runs"] if r["run_id"] == rb9][0]
        vb9.close()
        record(
            results, "B09",
            qb9["delivery_version"] == 2 and qb9["delivery_status"] == "DELIVERED"
            and qb9["technical_status"] == "STALE_PRIOR_DELIVERY"
            and qb9["technical_verification"]["verified"] is False,
            str(qb9),
        )

        # B10: new version delivered AND newly verified -> delivery=DELIVERED, technical=PASSED, tagged version 2
        cfg_b10, vb10 = _new_vault(base, "b10")
        rb10 = _start_plan(vb10)
        _delivered_v1(vb10, rb10, delivery_id="pkg", artifact_version="v1",
                      tv={"status": "PASSED", "method": "deterministic", "subject": "c1", "exit_code": 0})
        _exec_step(vb10, rb10, output_produced=True, delivery_status="DELIVERED", delivered_at=TS2,
                   delivery_id="pkg", artifact_version="v2",
                   technical_verification={"status": "PASSED", "method": "deterministic", "subject": "c2", "exit_code": 0})
        qb10 = [r for r in vb10.query_context(limit=10)["relevant_runs"] if r["run_id"] == rb10][0]
        vb10.close()
        record(
            results, "B10",
            qb10["delivery_version"] == 2 and qb10["delivery_status"] == "DELIVERED"
            and qb10["technical_status"] == "PASSED" and qb10["technical_verification"]["verified"] is True
            and qb10["technical_verification"]["delivery_version"] == 2,
            str(qb10["technical_verification"]),
        )

        # B11: new version after correction (output_produced=True, NO delivery_status) -> output=PRODUCED, delivery=UNKNOWN
        cfg_b11, vb11 = _new_vault(base, "b11")
        rb11 = _start_plan(vb11)
        _delivered_v1(vb11, rb11, delivery_id="pkg", artifact_version="v1",
                      tv={"status": "PASSED", "method": "deterministic", "subject": "c1", "exit_code": 0})
        vb11.close_run(rb11, outcome="MINOR_CORRECTION", notes="fix bug")
        _exec_step(vb11, rb11, output_produced=True, delivery_id="pkg", artifact_version="v2")
        qb11 = [r for r in vb11.query_context(limit=10)["relevant_runs"] if r["run_id"] == rb11][0]
        vb11.close()
        record(
            results, "B11",
            qb11["delivery_version"] == 2 and qb11["output_status"] == "PRODUCED"
            and qb11["delivery_status"] == "UNKNOWN"
            and qb11["technical_status"] == "STALE_PRIOR_DELIVERY",
            str(qb11),
        )

        # B12: simple feedback without version change keeps version 1, DELIVERED, PASSED
        record(
            results, "B12",
            qb2["delivery_version"] == 1 and qb2["delivery_status"] == "DELIVERED"
            and qb2["technical_status"] == "PASSED",
            str(qb2),
        )

        # B13: confirmed acceptance on v1 followed by v2 -> acceptance NOT transferred to v2
        cfg_b13, vb13 = _new_vault(base, "b13", acceptance_verifier=_sim_acc_verifier)
        rb13 = _start_plan(vb13, task_family="ver_acc")
        _delivered_v1(vb13, rb13, delivery_id="pkg", artifact_version="v1",
                      tv={"status": "PASSED", "method": "deterministic", "subject": "c1", "exit_code": 0})
        vb13.close_run(
            rb13, outcome="FIRST_PASS_ACCEPTED", delivery_id="pkg", artifact_version="v1",
            acceptance={"provenance": "runtime_attested", "attested_by": "sim_host_approval_channel",
                        "confirmed_after_delivery": True, "pertinent_to_result": True, "actor_type": "human"},
        )
        _exec_step(vb13, rb13, output_produced=True, delivery_status="DELIVERED", delivered_at=TS2,
                   delivery_id="pkg", artifact_version="v2",
                   technical_verification={"status": "PASSED", "method": "deterministic", "subject": "c2", "exit_code": 0})
        vb13.record_feedback(rb13, outcome="OUTCOME_UNKNOWN", notes="v2 awaiting review", delivery_id="pkg", artifact_version="v2")
        qb13 = [r for r in vb13.query_context(limit=10)["relevant_runs"] if r["run_id"] == rb13][0]
        rb13_row = vb13.conn.execute("SELECT acceptance_json FROM run_state WHERE run_id=?", (rb13,)).fetchone()
        acc13 = json.loads(rb13_row["acceptance_json"])
        ro13 = _ro_run(cfg_b13, rb13, acceptance_verifier=_sim_acc_verifier)
        vb13.close()
        record(
            results, "B13",
            qb13["delivery_version"] == 2
            and qb13["human_acceptance_confirmed"] is False
            and ro13["human_acceptance_confirmed"] is False
            and len(acc13.get("prior_version_acceptances") or []) == 1
            and acc13["prior_version_acceptances"][0].get("artifact_version") == "v1",
            f"sql_acc={acc13} ro_conf={ro13['human_acceptance_confirmed']}",
        )

        # B14: feedback explicitly referencing prior version v1 while current is v2 -> does NOT bump to v3 or overwrite v2
        cfg_b14, vb14 = _new_vault(base, "b14")
        rb14 = _start_plan(vb14)
        _delivered_v1(vb14, rb14, delivery_id="pkg", artifact_version="v1",
                      tv={"status": "PASSED", "method": "deterministic", "subject": "c1", "exit_code": 0})
        _exec_step(vb14, rb14, output_produced=True, delivery_status="DELIVERED", delivered_at=TS2,
                   delivery_id="pkg", artifact_version="v2",
                   technical_verification={"status": "PASSED", "method": "deterministic", "subject": "c2", "exit_code": 0})
        vb14.close_run(rb14, outcome="OUTCOME_UNKNOWN", delivery_id="pkg", artifact_version="v1", notes="late v1 note")
        qb14 = [r for r in vb14.query_context(limit=10)["relevant_runs"] if r["run_id"] == rb14][0]
        vb14.close()
        record(
            results, "B14",
            qb14["delivery_version"] == 2
            and qb14["technical_verification"].get("artifact_version") == "v2"
            and qb14["technical_status"] == "PASSED",
            str(qb14["technical_verification"]),
        )

        # B15: version_history, delivery_history, verification_history preserved
        tv13 = qb13["technical_verification"]
        record(
            results, "B15",
            len(tv13.get("version_history") or []) >= 2
            and len(tv13.get("delivery_history") or []) >= 2
            and len(tv13.get("verification_history") or []) >= 2,
            f"tv13={tv13}",
        )

        # B16: SQLite, ReadOnlyVaultReader, compact(), rebuild_cache() parity on B13
        cfg_b16, vb16 = _new_vault(base, "b16", acceptance_verifier=_sim_acc_verifier)
        rb16 = _start_plan(vb16)
        _delivered_v1(vb16, rb16, delivery_id="pkg", artifact_version="v1",
                      tv={"status": "PASSED", "method": "deterministic", "subject": "c1", "exit_code": 0})
        _exec_step(vb16, rb16, output_produced=True, delivery_id="pkg", artifact_version="v2")
        vb16.close_run(rb16, outcome="OUTCOME_UNKNOWN")
        vb16.compact()
        idx_recent = json.loads((Path(cfg_b16.vault_root) / "index" / "recent-runs.json").read_text(encoding="utf-8"))
        idx_r = [r for r in idx_recent if r["run_id"] == rb16][0]
        vb16.rebuild_cache()
        sql_r = [r for r in vb16.query_context(limit=10)["relevant_runs"] if r["run_id"] == rb16][0]
        ro_r = _ro_run(cfg_b16, rb16, acceptance_verifier=_sim_acc_verifier)
        vb16.close()
        record(
            results, "B16",
            sql_r["delivery_version"] == ro_r["delivery_version"] == idx_r["delivery_version"] == 2
            and sql_r["delivery_status"] == ro_r["delivery_status"] == idx_r["delivery_status"] == "UNKNOWN"
            and sql_r["output_status"] == ro_r["output_status"] == idx_r["output_status"] == "PRODUCED"
            and sql_r["technical_status"] == ro_r["technical_status"] == idx_r["technical_status"] == "STALE_PRIOR_DELIVERY",
            f"sql={sql_r['delivery_status']} ro={ro_r['delivery_status']} idx={idx_r['delivery_status']}",
        )

        # =====================================================================
        # GROUP C (C01-C15): Preservation of confirmed human acceptance across behavioral feedback
        # =====================================================================

        def _make_confirmed_run(subname: str, *, with_verifier: bool = True):
            ver = _sim_acc_verifier if with_verifier else None
            cfg_x, vx = _new_vault(base, subname, acceptance_verifier=ver)
            rx = _start_plan(vx, task_family="beh_test")
            _delivered_v1(vx, rx, delivery_id="D1", artifact_version="v1",
                          tv={"status": "PASSED", "method": "deterministic", "subject": "c1", "exit_code": 0})
            acc_ev = vx.close_run(
                rx, outcome="FIRST_PASS_ACCEPTED", delivery_id="D1", artifact_version="v1",
                acceptance={"provenance": "runtime_attested", "attested_by": "sim_host_approval_channel",
                            "confirmed_after_delivery": True, "pertinent_to_result": True, "actor_type": "human"},
            )
            return cfg_x, vx, rx, acc_ev["event_id"]

        # C01: confirmed acceptance + used_as_base preserves CONFIRMED_HUMAN_ACCEPTED
        cfg_c1, vc1, rc1, acc_eid_c1 = _make_confirmed_run("c01")
        fb_c1 = vc1.record_feedback(rc1, outcome="OUTCOME_UNKNOWN", behavioral_signals=["used_as_base"])
        qc_c1 = vc1.query_context(limit=10)["relevant_runs"][0]
        ro_c1 = _ro_run(cfg_c1, rc1, acceptance_verifier=_sim_acc_verifier)
        vc1.close()
        record(
            results, "C01",
            qc_c1["acceptance_status"] == "CONFIRMED_HUMAN_ACCEPTED"
            and qc_c1["human_acceptance_confirmed"] is True
            and qc_c1["confirmed_first_pass"] is True
            and "used_as_base" in qc_c1["behavioral_signals"]
            and ro_c1["human_acceptance_confirmed"] is True,
            f"sql={qc_c1} ro={ro_c1}",
        )

        # C02: + reused_solution
        cfg_c2, vc2, rc2, _ = _make_confirmed_run("c02")
        vc2.record_feedback(rc2, outcome="OUTCOME_UNKNOWN", behavioral_signals=["reused_solution"])
        qc_c2 = vc2.query_context(limit=10)["relevant_runs"][0]
        vc2.close()
        record(results, "C02", qc_c2["human_acceptance_confirmed"] is True and "reused_solution" in qc_c2["behavioral_signals"], str(qc_c2))

        # C03: + kept_agent_choice
        cfg_c3, vc3, rc3, _ = _make_confirmed_run("c03")
        vc3.record_feedback(rc3, outcome="OUTCOME_UNKNOWN", behavioral_signals=["kept_agent_choice"])
        qc_c3 = vc3.query_context(limit=10)["relevant_runs"][0]
        vc3.close()
        record(results, "C03", qc_c3["human_acceptance_confirmed"] is True and "kept_agent_choice" in qc_c3["behavioral_signals"], str(qc_c3))

        # C04: + scope_extension=True
        cfg_c4, vc4, rc4, _ = _make_confirmed_run("c04")
        vc4.record_feedback(rc4, outcome="OUTCOME_UNKNOWN", scope_extension=True)
        qc_c4 = vc4.query_context(limit=10)["relevant_runs"][0]
        vc4.close()
        record(results, "C04", qc_c4["human_acceptance_confirmed"] is True and "scope_extension_requested" in qc_c4["behavioral_signals"], str(qc_c4))

        # C05: + neutral note-only OUTCOME_UNKNOWN without acceptance
        cfg_c5, vc5, rc5, _ = _make_confirmed_run("c05")
        vc5.record_feedback(rc5, outcome="OUTCOME_UNKNOWN", notes="logged followup")
        qc_c5 = vc5.query_context(limit=10)["relevant_runs"][0]
        vc5.close()
        record(results, "C05", qc_c5["human_acceptance_confirmed"] is True and qc_c5["acceptance_status"] == "CONFIRMED_HUMAN_ACCEPTED", str(qc_c5))

        # C06: multiple consecutive behavioral signals
        cfg_c6, vc6, rc6, acc_eid_c6 = _make_confirmed_run("c06")
        fb6a = vc6.record_feedback(rc6, outcome="OUTCOME_UNKNOWN", behavioral_signals=["used_as_base"])
        vc6.record_feedback(rc6, outcome="OUTCOME_UNKNOWN", behavioral_signals=["reused_solution"])
        vc6.record_feedback(rc6, outcome="OUTCOME_UNKNOWN", scope_extension=True)
        qc_c6 = vc6.query_context(limit=10)["relevant_runs"][0]
        vc6.close()
        record(
            results, "C06",
            qc_c6["human_acceptance_confirmed"] is True
            and set(["used_as_base", "reused_solution", "scope_extension_requested"]).issubset(set(qc_c6["behavioral_signals"]))
            and len(qc_c6["outcome_history"]) == 4,
            str(qc_c6),
        )

        # C07: confirmed acceptance followed by explicit rejection supersedes
        cfg_c7, vc7, rc7, _ = _make_confirmed_run("c07")
        vc7.record_feedback(rc7, outcome="FAILED", behavioral_signals=["explicit_rejection"], notes="rejected later")
        qc_c7 = vc7.query_context(limit=10)["relevant_runs"][0]
        vc7.close()
        record(
            results, "C07",
            qc_c7["acceptance_status"] == "REJECTED" and qc_c7["human_acceptance_confirmed"] is False
            and qc_c7["outcome"] == "FAILED",
            str(qc_c7),
        )

        # C08: confirmed acceptance followed by correction request supersedes
        cfg_c8, vc8, rc8, _ = _make_confirmed_run("c08")
        vc8.record_feedback(rc8, outcome="MINOR_CORRECTION", behavioral_signals=["correction_requested"], notes="needs tweak")
        qc_c8 = vc8.query_context(limit=10)["relevant_runs"][0]
        vc8.close()
        record(
            results, "C08",
            qc_c8["acceptance_status"] == "CORRECTION_RECORDED" and qc_c8["human_acceptance_confirmed"] is False
            and qc_c8["outcome"] == "MINOR_CORRECTION",
            str(qc_c8),
        )

        # C09: confirmed acceptance on v1 does NOT transfer to v2
        record(
            results, "C09",
            qb13["delivery_version"] == 2 and qb13["human_acceptance_confirmed"] is False,
            str(qb13),
        )

        # C10: retract() on acceptance event removes acceptance; remaining used_as_base -> BEHAVIORAL_SIGNAL_ONLY
        cfg_c10, vc10, rc10, acc_eid_c10 = _make_confirmed_run("c10")
        vc10.record_feedback(rc10, outcome="OUTCOME_UNKNOWN", behavioral_signals=["used_as_base"])
        vc10.retract(acc_eid_c10, reason="mistaken confirmation")
        qc_c10 = vc10.query_context(limit=10)["relevant_runs"][0]
        ro_c10 = _ro_run(cfg_c10, rc10, acceptance_verifier=_sim_acc_verifier)
        vc10.close()
        record(
            results, "C10",
            qc_c10["acceptance_status"] == "BEHAVIORAL_SIGNAL_ONLY"
            and qc_c10["human_acceptance_confirmed"] is False
            and ro_c10["acceptance_status"] == "BEHAVIORAL_SIGNAL_ONLY"
            and ro_c10["human_acceptance_confirmed"] is False,
            f"sql={qc_c10['acceptance_status']} ro={ro_c10['acceptance_status']}",
        )

        # C11: retract() on subsequent behavioral feedback preserves earlier acceptance & removes retracted signal
        cfg_c11, vc11, rc11, acc_eid_c11 = _make_confirmed_run("c11")
        fb11 = vc11.record_feedback(rc11, outcome="OUTCOME_UNKNOWN", behavioral_signals=["used_as_base"])
        vc11.retract(fb11["event_id"], reason="remove signal")
        qc_c11 = vc11.query_context(limit=10)["relevant_runs"][0]
        vc11.close()
        record(
            results, "C11",
            qc_c11["human_acceptance_confirmed"] is True
            and "used_as_base" not in qc_c11["behavioral_signals"],
            str(qc_c11),
        )

        # C12: rebuild_cache() after complex sequence produces identical projection
        vc6b_cfg = cfg_c6
        vc6b = AWAVault(vc6b_cfg, acceptance_verifier=_sim_acc_verifier)
        vc6b.rebuild_cache()
        qc_c6_rebuilt = vc6b.query_context(limit=10)["relevant_runs"][0]
        vc6b.close()
        record(
            results, "C12",
            qc_c6_rebuilt["acceptance_status"] == qc_c6["acceptance_status"]
            and qc_c6_rebuilt["human_acceptance_confirmed"] == qc_c6["human_acceptance_confirmed"]
            and qc_c6_rebuilt["behavioral_signals"] == qc_c6["behavioral_signals"],
            str(qc_c6_rebuilt),
        )

        # C13: parity across SQLite, ReadOnlyVaultReader, and compact()/recent-runs.json (with & without verifier)
        vc1_reopen = AWAVault(cfg_c1, acceptance_verifier=_sim_acc_verifier)
        vc1_reopen.compact()
        idx_c1 = json.loads((Path(cfg_c1.vault_root) / "index" / "recent-runs.json").read_text(encoding="utf-8"))[0]
        vc1_reopen.close()
        _, vc1_nover, rc1_nover, _ = _make_confirmed_run("c13_nover", with_verifier=False)
        vc1_nover.record_feedback(rc1_nover, outcome="OUTCOME_UNKNOWN", behavioral_signals=["used_as_base"])
        qc_nover = vc1_nover.query_context(limit=10)["relevant_runs"][0]
        vc1_nover.close()
        record(
            results, "C13",
            qc_c1["acceptance_status"] == ro_c1["acceptance_status"] == idx_c1["acceptance_status"] == "CONFIRMED_HUMAN_ACCEPTED"
            and qc_c1["human_acceptance_confirmed"] is ro_c1["human_acceptance_confirmed"] is idx_c1["human_acceptance_confirmed"] is True
            and qc_nover["human_acceptance_confirmed"] is False
            and qc_nover["acceptance_status"] == "UNVERIFIED_ATTESTATION_CLAIM",
            f"idx={idx_c1['acceptance_status']} nover={qc_nover['acceptance_status']}",
        )

        # C14: accepted_by_event_id preserves original acceptance event id & attested_by/provenance
        vc1_row = AWAVault(cfg_c1, acceptance_verifier=_sim_acc_verifier)
        acc_json_c1 = json.loads(vc1_row.conn.execute("SELECT acceptance_json FROM run_state WHERE run_id=?", (rc1,)).fetchone()["acceptance_json"])
        vc1_row.close()
        record(
            results, "C14",
            acc_json_c1.get("accepted_by_event_id") == acc_eid_c1
            and acc_json_c1.get("accepted_by_event_id") != fb_c1["event_id"]
            and acc_json_c1.get("attested_by") == "sim_host_approval_channel"
            and acc_json_c1.get("provenance") == "runtime_attested",
            str(acc_json_c1),
        )

        # C15: evaluative_run_counts counts confirmed run ONCE across multiple feedbacks
        vc6_row = AWAVault(cfg_c6, acceptance_verifier=_sim_acc_verifier)
        ec_c6 = vc6_row.query_context(task_family="beh_test", limit=10)["evaluative_run_counts"]
        vc6_row.close()
        record(
            results, "C15",
            ec_c6["confirmed_human_accepted_outcomes"] == 1
            and ec_c6["confirmed_first_pass_accepted_outcomes"] == 1
            and ec_c6["verified_positive_outcomes"] == 1,
            str(ec_c6),
        )

        # =====================================================================
        # GROUP D (D01-D18): Config-defined isolated_root on --read-only --vault & compatible narrowing
        # =====================================================================
        fake_home = base / "fake_home"
        global_dir = fake_home / ".ai-work-architect"
        global_dir.mkdir(parents=True)
        global_vault = fake_home / "global_vault"
        (global_dir / "config.json").write_text(json.dumps({
            "config_version": "0.1", "device_id": "global-dev", "environment_id": "global-env",
            "mode": "LOCAL", "vault_root": str(global_vault), "cache_db": str(global_dir / "cache.sqlite"),
        }), encoding="utf-8")
        # Seed global vault
        AWAVault(AWAConfig.load(global_dir / "config.json")).close()

        # Prepare isolated perimeter & internal vault
        iso_box = base / "iso_box"
        iso_box.mkdir(parents=True)
        iso_cfg = iso_box / "cfg.json"
        iso_vault = iso_box / "vault"
        iso_cfg.write_text(json.dumps({
            "config_version": "0.1", "device_id": "iso-dev", "environment_id": "iso-env",
            "mode": "LOCAL", "vault_root": str(iso_vault), "cache_db": str(iso_box / "cache.sqlite"),
            "isolated_root": str(iso_box),
        }), encoding="utf-8")
        vi_seed = AWAVault(AWAConfig.load(iso_cfg))
        vi_seed.compact()
        vi_seed.close()

        # Prepare external vault outside iso_box
        ext_dir = base / "external_shared"
        ext_cfg = ext_dir / "alt_cfg.json"
        ext_vault = ext_dir / "ext_vault"
        ext_dir.mkdir(parents=True)
        ext_cfg.write_text(json.dumps({
            "config_version": "0.1", "device_id": "ext-dev", "environment_id": "ext-env",
            "mode": "SHARED_CLOUD", "shared_provider": "google_drive",
            "vault_root": str(ext_vault), "cache_db": str(ext_dir / "ext_cache.sqlite"),
        }), encoding="utf-8")
        ve_seed = AWAVault(AWAConfig.load(ext_cfg))
        ve_seed.start_run(project_id="ext", task_family="ext", description="ext run")
        ve_seed.compact()
        ve_seed.close()

        # Compatible inner config inside iso_box
        inner_box = iso_box / "inner"
        inner_box.mkdir()
        inner_cfg = inner_box / "cfg.json"
        inner_vault = inner_box / "vault"
        inner_cfg.write_text(json.dumps({
            "config_version": "0.1", "device_id": "in-dev", "environment_id": "in-env",
            "mode": "LOCAL", "vault_root": str(inner_vault), "cache_db": str(inner_box / "cache.sqlite"),
            "isolated_root": str(inner_box),
        }), encoding="utf-8")
        vin_seed = AWAVault(AWAConfig.load(inner_cfg))
        vin_seed.compact()
        vin_seed.close()

        # Outer-config inside inner_box pointing isolated_root=iso_box, vault inside inner_box
        outer_in_inner_cfg = inner_box / "cfg_outer_iso.json"
        outer_in_inner_cfg.write_text(json.dumps({
            "config_version": "0.1", "device_id": "oi-dev", "environment_id": "oi-env",
            "mode": "LOCAL", "vault_root": str(inner_vault), "cache_db": str(inner_box / "cache.sqlite"),
            "isolated_root": str(iso_box),
        }), encoding="utf-8")

        # Disjoint box_b
        box_b = base / "box_b"
        box_b.mkdir()

        # Invalid & incomplete configs inside iso_box
        bad_json_cfg = iso_box / "bad.json"
        bad_json_cfg.write_text("{not-json", encoding="utf-8")
        incomplete_cfg = iso_box / "incomplete.json"
        incomplete_cfg.write_text(json.dumps({"device_id": "only"}), encoding="utf-8")

        clean_env = {
            k: v for k, v in os.environ.items()
            if k not in {ENV_CONFIG_PATH, ENV_ISOLATED_ROOT, "AWA_VAULT_ROOT", "AWA_DEVICE_ID", "AWA_ENVIRONMENT_ID"}
        }
        clean_env["HOME"] = str(fake_home)
        clean_env["USERPROFILE"] = str(fake_home)

        def _run_cli(args_list: List[str], *, env_extra: Dict[str, str] | None = None, cwd: Path = iso_box):
            e = dict(clean_env)
            if env_extra:
                e.update(env_extra)
            return subprocess.run(CLI + args_list, env=e, cwd=str(cwd), capture_output=True, text=True)

        # D01: isolated_root only in config via --config
        p_d01 = _run_cli(["--config", str(iso_cfg), "status"])
        j_d01 = json.loads(p_d01.stdout) if p_d01.returncode == 0 else {}
        record(
            results, "D01",
            p_d01.returncode == 0 and j_d01.get("isolation_mode") == "ISOLATED"
            and j_d01.get("perimeter_enforced") is True
            and Path(j_d01.get("isolated_root", "")).resolve() == iso_box.resolve(),
            f"rc={p_d01.returncode} out={p_d01.stdout} err={p_d01.stderr}",
        )

        # D02: isolated_root only in config via AWA_CONFIG_PATH
        p_d02 = _run_cli(["status"], env_extra={ENV_CONFIG_PATH: str(iso_cfg)})
        j_d02 = json.loads(p_d02.stdout) if p_d02.returncode == 0 else {}
        record(
            results, "D02",
            p_d02.returncode == 0 and j_d02.get("isolation_mode") == "ISOLATED" and j_d02.get("perimeter_enforced") is True,
            f"rc={p_d02.returncode} out={p_d02.stdout}",
        )

        # D03: config with isolated_root + --read-only --vault <external> -> REJECTED (exit 2)
        p_d03a = _run_cli(["--config", str(iso_cfg), "--read-only", "--vault", str(ext_vault), "status"])
        p_d03b = _run_cli(["--read-only", "--vault", str(ext_vault), "status"], env_extra={ENV_CONFIG_PATH: str(iso_cfg)})
        record(
            results, "D03",
            p_d03a.returncode == 2 and p_d03b.returncode == 2,
            f"a_rc={p_d03a.returncode} err={p_d03a.stderr} | b_rc={p_d03b.returncode} err={p_d03b.stderr}",
        )

        # D04: config with isolated_root + --read-only --vault <internal> -> SUCCEEDS (exit 0), ISOLATED
        p_d04 = _run_cli(["--config", str(iso_cfg), "--read-only", "--vault", str(iso_vault), "status"])
        j_d04 = json.loads(p_d04.stdout) if p_d04.returncode == 0 else {}
        record(
            results, "D04",
            p_d04.returncode == 0 and j_d04.get("isolation_mode") == "ISOLATED" and j_d04.get("perimeter_enforced") is True,
            f"rc={p_d04.returncode} out={p_d04.stdout} err={p_d04.stderr}",
        )

        # D05: config with isolated_root + --read-only --index-only --vault <external> -> REJECTED (exit 2)
        p_d05 = _run_cli(["--config", str(iso_cfg), "--read-only", "--index-only", "--vault", str(ext_vault), "status"])
        record(results, "D05", p_d05.returncode == 2, f"rc={p_d05.returncode} err={p_d05.stderr}")

        # D06: config with isolated_root + --read-only --index-only --vault <internal> -> SUCCEEDS PARTIAL_INDEX_ONLY
        p_d06 = _run_cli(["--config", str(iso_cfg), "--read-only", "--index-only", "--vault", str(iso_vault), "status"])
        j_d06 = json.loads(p_d06.stdout) if p_d06.returncode == 0 else {}
        record(
            results, "D06",
            p_d06.returncode == 0 and (j_d06.get("_read_meta") or {}).get("completeness") == "PARTIAL_INDEX_ONLY"
            and j_d06.get("isolation_mode") == "ISOLATED",
            f"rc={p_d06.returncode} out={p_d06.stdout}",
        )

        # D07: AWA_ISOLATED_ROOT env + alternative config inside/outside perimeter
        p_d07_in = _run_cli(["--config", str(inner_cfg), "--read-only", "--vault", str(inner_vault), "status"],
                            env_extra={ENV_ISOLATED_ROOT: str(iso_box)})
        p_d07_out = _run_cli(["--config", str(ext_cfg), "status"], env_extra={ENV_ISOLATED_ROOT: str(iso_box)})
        record(results, "D07", p_d07_in.returncode == 0 and p_d07_out.returncode == 2, f"in={p_d07_in.returncode} out={p_d07_out.returncode}")

        # D08: --isolated-root CLI + alternative config inside/outside perimeter
        p_d08_in = _run_cli(["--isolated-root", str(iso_box), "--config", str(inner_cfg), "status"])
        p_d08_out = _run_cli(["--isolated-root", str(iso_box), "--config", str(ext_cfg), "status"])
        record(results, "D08", p_d08_in.returncode == 0 and p_d08_out.returncode == 2, f"in={p_d08_in.returncode} out={p_d08_out.returncode}")

        # D09: compatible perimeters of different widths preserve most restrictive perimeter
        p_d09a = _run_cli(["--config", str(inner_cfg), "status"], env_extra={ENV_ISOLATED_ROOT: str(iso_box)})
        p_d09b = _run_cli(["--config", str(outer_in_inner_cfg), "status"], env_extra={ENV_ISOLATED_ROOT: str(inner_box)})
        j_d09a = json.loads(p_d09a.stdout) if p_d09a.returncode == 0 else {}
        j_d09b = json.loads(p_d09b.stdout) if p_d09b.returncode == 0 else {}
        record(
            results, "D09",
            p_d09a.returncode == 0 and p_d09b.returncode == 0
            and Path(j_d09a.get("isolated_root", "")).resolve() == inner_box.resolve()
            and Path(j_d09b.get("isolated_root", "")).resolve() == inner_box.resolve(),
            f"a_rc={p_d09a.returncode} b_rc={p_d09b.returncode} a_err={p_d09a.stderr} b_err={p_d09b.stderr}",
        )

        # D10: incompatible disjoint perimeters -> REJECTED
        p_d10 = _run_cli(["--config", str(iso_cfg), "status"], env_extra={ENV_ISOLATED_ROOT: str(box_b)})
        record(results, "D10", p_d10.returncode == 2, f"rc={p_d10.returncode} err={p_d10.stderr}")

        # D11: ordinary alternative config without isolated_root + external shared Vault works
        p_d11_rw = _run_cli(["--config", str(ext_cfg), "status"], cwd=ext_dir)
        p_d11_ro = _run_cli(["--config", str(ext_cfg), "--read-only", "--vault", str(ext_vault), "status"], cwd=ext_dir)
        j_d11_ro = json.loads(p_d11_ro.stdout) if p_d11_ro.returncode == 0 else {}
        record(
            results, "D11",
            p_d11_rw.returncode == 0 and p_d11_ro.returncode == 0
            and j_d11_ro.get("isolation_mode") == "ORDINARY"
            and j_d11_ro.get("perimeter_enforced") is False
            and j_d11_ro.get("mode") == "SHARED_CLOUD",
            f"rw={p_d11_rw.returncode} ro={p_d11_ro.returncode} out={p_d11_ro.stdout}",
        )

        # D12: pure --read-only --vault with NO config/env/isolation works without reading global
        p_d12 = _run_cli(["--read-only", "--vault", str(ext_vault), "status"], cwd=base)
        j_d12 = json.loads(p_d12.stdout) if p_d12.returncode == 0 else {}
        record(
            results, "D12",
            p_d12.returncode == 0 and j_d12.get("config_selection_mode") == "READ_ONLY_VAULT_PATH"
            and j_d12.get("isolation_mode") == "ORDINARY",
            f"rc={p_d12.returncode} out={p_d12.stdout}",
        )

        # D13: invalid or incomplete config with --read-only --vault <external> fails safely (never reads ext_vault!)
        p_d13_bad = _run_cli(["--config", str(bad_json_cfg), "--read-only", "--vault", str(ext_vault), "status"])
        p_d13_inc = _run_cli(["--config", str(incomplete_cfg), "--read-only", "--vault", str(ext_vault), "status"])
        p_d13_deg = _run_cli(["--config", str(bad_json_cfg), "--read-only", "--vault", str(ext_vault), "--allow-degraded", "status"])
        j_d13_deg = json.loads(p_d13_deg.stdout) if p_d13_deg.returncode == 0 else {}
        record(
            results, "D13",
            p_d13_bad.returncode == 2 and p_d13_inc.returncode == 2
            and j_d13_deg.get("persistence_status") == "UNAVAILABLE"
            and j_d13_deg.get("fallback_to_global") is False,
            f"bad={p_d13_bad.returncode} inc={p_d13_inc.returncode} deg={j_d13_deg}",
        )

        # D14: Safe failure on missing config without consulting global sentinel
        absent_cfg = iso_box / "does_not_exist.json"
        p_d14 = _run_cli(["--config", str(absent_cfg), "--read-only", "--vault", str(ext_vault), "status"])
        p_d14_deg = _run_cli(["--config", str(absent_cfg), "--read-only", "--vault", str(ext_vault), "--allow-degraded", "status"])
        j_d14 = json.loads(p_d14_deg.stdout) if p_d14_deg.returncode == 0 else {}
        record(
            results, "D14",
            p_d14.returncode == 2 and j_d14.get("persistence_status") == "UNAVAILABLE"
            and j_d14.get("fallback_to_global") is False,
            f"rc={p_d14.returncode} deg={j_d14}",
        )

        # D15: In-process sys.addaudithook verifying ZERO touches on external vault AND fake_home
        touched_forbidden: List[str] = []
        hook_active = [False]
        ext_norm = str(ext_vault.resolve()).lower()
        home_norm = str(fake_home.resolve()).lower()

        def _audit_hook(event: str, args: tuple) -> None:
            if not hook_active[0]:
                return
            if event in {"open", "os.listdir", "os.scandir", "os.stat", "sqlite3.connect", "pathlib.Path.glob"}:
                if args:
                    p_str = str(args[0]).lower()
                    if ext_norm in p_str or home_norm in p_str:
                        touched_forbidden.append(f"{event}:{args[0]}")

        sys.addaudithook(_audit_hook)
        saved_env = dict(os.environ)
        try:
            for k in (ENV_CONFIG_PATH, ENV_ISOLATED_ROOT):
                os.environ.pop(k, None)
            os.environ["HOME"] = str(fake_home)
            os.environ["USERPROFILE"] = str(fake_home)
            hook_active[0] = True
            exit_code_d15 = None
            buf = io.StringIO()
            try:
                parsed = awa_cli.parser().parse_args(
                    ["--config", str(iso_cfg), "--read-only", "--vault", str(ext_vault), "status"]
                )
                with redirect_stdout(buf):
                    awa_cli.run(parsed)
            except (IsolationViolationError, SystemExit) as exc:
                exit_code_d15 = 2
            hook_active[0] = False
        finally:
            hook_active[0] = False
            os.environ.clear()
            os.environ.update(saved_env)

        record(
            results, "D15",
            exit_code_d15 == 2 and len(touched_forbidden) == 0,
            f"exit_code={exit_code_d15} touched_forbidden={touched_forbidden}",
        )

        # D16: Recursive SHA-256 invariance across read-only paths
        snap_before = {
            "global": _snapshot_tree(fake_home),
            "iso": _snapshot_tree(iso_box),
            "ext": _snapshot_tree(ext_dir),
        }
        _run_cli(["--config", str(iso_cfg), "--read-only", "--vault", str(iso_vault), "query-context"])
        _run_cli(["--config", str(iso_cfg), "--read-only", "--vault", str(ext_vault), "status"])
        _run_cli(["--read-only", "--vault", str(ext_vault), "status"], cwd=base)
        snap_after = {
            "global": _snapshot_tree(fake_home),
            "iso": _snapshot_tree(iso_box),
            "ext": _snapshot_tree(ext_dir),
        }
        record(results, "D16", snap_before == snap_after, "zero persistent or temporary file mutations")

        # D17: CLI option order equivalence before/after subcommand
        p_d17a = _run_cli(["--config", str(iso_cfg), "--read-only", "--vault", str(ext_vault), "status"])
        p_d17b = _run_cli(["status", "--config", str(iso_cfg), "--read-only", "--vault", str(ext_vault)])
        p_d17c = _run_cli(["--config", str(iso_cfg), "--read-only", "--vault", str(iso_vault), "status"])
        p_d17d = _run_cli(["status", "--config", str(iso_cfg), "--read-only", "--vault", str(iso_vault)])
        record(
            results, "D17",
            p_d17a.returncode == 2 and p_d17b.returncode == 2 and p_d17c.returncode == 0 and p_d17d.returncode == 0,
            f"ext=({p_d17a.returncode},{p_d17b.returncode}) int=({p_d17c.returncode},{p_d17d.returncode})",
        )

        # D18: Doc/code coherence check (config-defined isolated_root accurately documented without extra doc edits)
        skill_en = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        skill_it = (ROOT / "docs" / "it" / "SKILL_IT.md").read_text(encoding="utf-8")
        pers_en = (ROOT / "references" / "persistence.md").read_text(encoding="utf-8")
        pers_it = (ROOT / "docs" / "it" / "references" / "persistence.md").read_text(encoding="utf-8")
        record(
            results, "D18",
            "isolated_root" in pers_en and "isolated_root" in pers_it
            and "AWA_ISOLATED_ROOT" in skill_en and "AWA_ISOLATED_ROOT" in skill_it
            and VERSION.startswith("0.8.0") and SCHEMA_VERSION == "1.0",
            f"VERSION={VERSION} CACHE_VERSION={CACHE_VERSION} SCHEMA_VERSION={SCHEMA_VERSION}",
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
        raise AssertionError(f"Failed {len(failed)}/{len(res)} Block A.2 checks: {ids}\n" + "\n".join(f"{r['id']}: {r['detail']}" for r in failed[:15]))
    print(f"AWA v{VERSION} RC4 Block A.2 test ({len(res)} checks A01-D18): PASS")


if __name__ == "__main__":
    main()
