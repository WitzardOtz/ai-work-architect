#!/usr/bin/env python3
"""Deterministic regression suite for RC4 Block A.1 covering all 67 mandatory cases:
A01-A17 (Human acceptance trust boundary & provenance)
B01-B17 (Execution, output production, delivery, and technical verification separation)
C01-C15 (Multi-event chronological R1 state folding, feedback preservation, new delivery invalidation)
D01-D18 (Centralized read-only CLI gate & alternative config vs mandatory isolation perimeter)
"""
from __future__ import annotations
import sys
sys.dont_write_bytecode = True

import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

from awa_vault import (  # noqa: E402
    AWAConfig,
    AWAVault,
    IsolationViolationError,
    ReadOnlyVaultReader,
    VERSION,
    _evaluate_acceptance_state,
    _extract_execution_delivery_verification,
)

CLI = [sys.executable, "-B", str(SCRIPTS / "awa_cli.py")]
TEST_TIMESTAMP_1 = "2026-12-14T10:00:00Z"
TEST_TIMESTAMP_2 = "2026-12-14T10:05:00Z"
TEST_TIMESTAMP_EARLIER = "2026-12-14T09:55:00Z"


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


def _sim_external_verifier(ctx: Dict[str, Any]) -> bool:
    """Explicitly simulated external trust-boundary verifier for testing verified channels."""
    acc = ctx.get("acceptance") or {}
    return bool(
        acc.get("provenance") in {"runtime_attested", "dedicated_human_mechanism"}
        and acc.get("attested_by") == "sim_host_approval_channel"
        and acc.get("confirmed_after_delivery") is True
        and acc.get("pertinent_to_result") is True
        and acc.get("actor_type") != "model"
    )


def _delivered_exec(v: AWAVault, rid: str, plan_id: str, *, tv: Dict[str, Any] | None = None,
                    delivery_id: str = "D1") -> None:
    v.recommend(rid, {
        "plan_id": plan_id,
        "reconciliation_level": "STEP_RECONCILED",
        "planned_steps": [{"step_id": "S1", "planned_units": {"logical_units": 10}}],
    })
    pl: Dict[str, Any] = {
        "reconciles_plan_id": plan_id,
        "reconciliation_level": "STEP_RECONCILED",
        "execution_status": "COMPLETED",
        "output_produced": True,
        "delivery_status": "DELIVERED",
        "delivery_id": delivery_id,
        "delivered_at": TEST_TIMESTAMP_1,
        "executed_units": [{
            "exec_id": "E1", "linked_step_ids": ["S1"], "relation_to_plan": "1:1",
            "actual_units": {"logical_units": 10, "delivered_units": 10, "batches_executed": 1},
        }],
    }
    if tv is not None:
        pl["technical_verification"] = tv
    v.record_execution(rid, pl)


def run_all_checks() -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []

    # =========================================================================
    # GROUP A (A01-A17): Human acceptance trust boundary
    # =========================================================================
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        cfg = AWAConfig(
            mode="LOCAL", vault_root=str(base / "v_a"), device_id="DEV-A", environment_id="env-a",
            config_path=base / "cfg_a.json", cache_db=str(base / "cache_a.db"), isolated_root=str(base),
        )
        cfg.save()
        v = AWAVault(cfg)
        try:
            # A01: FIRST_PASS_ACCEPTED without provenance
            r = v.start_run(project_id="A", task_family="a01", description="A01")["run_id"]
            _delivered_exec(v, r, "PA01")
            res_a01 = v.close_run(r, outcome="FIRST_PASS_ACCEPTED")
            q = v.query_context(task_family="a01")["relevant_runs"][0]
            record(results, "A01", q["acceptance_status"] == "UNSUBSTANTIATED_SELF_DECLARED" and q["human_acceptance_confirmed"] is False and "acceptance_warning" in res_a01, str(q))

            # A02: Caller-declared runtime_attested with NO verifier (Python + CLI)
            r = v.start_run(project_id="A", task_family="a02", description="A02")["run_id"]
            _delivered_exec(v, r, "PA02")
            res_a02 = v.close_run(r, outcome="FIRST_PASS_ACCEPTED", acceptance={
                "provenance": "runtime_attested", "attested_by": "host_hook", "confirmed_after_delivery": True, "pertinent_to_result": True,
            })
            q = v.query_context(task_family="a02")["relevant_runs"][0]
            record(results, "A02", q["human_acceptance_confirmed"] is False and q["acceptance_status"] == "UNVERIFIED_ATTESTATION_CLAIM" and "acceptance_warning" in res_a02, str(q))

            # A03: Caller-declared dedicated_human_mechanism with NO verifier
            r = v.start_run(project_id="A", task_family="a03", description="A03")["run_id"]
            _delivered_exec(v, r, "PA03")
            v.close_run(r, outcome="FIRST_PASS_ACCEPTED", acceptance={"provenance": "dedicated_human_mechanism"})
            q = v.query_context(task_family="a03")["relevant_runs"][0]
            record(results, "A03", q["human_acceptance_confirmed"] is False and q["acceptance_status"] in {"UNVERIFIED_ATTESTATION_CLAIM", "UNSUBSTANTIATED_SELF_DECLARED"}, str(q))

            # A04: Acceptance with missing confirmation fields (with external verifier active!)
            ev_a04 = _evaluate_acceptance_state(
                outcome="FIRST_PASS_ACCEPTED", delivery_status="DELIVERED",
                direct_payload={"outcome": "FIRST_PASS_ACCEPTED", "acceptance": {"provenance": "runtime_attested"}},
                acceptance_verifier=_sim_external_verifier,
            )
            record(results, "A04", ev_a04["human_acceptance_confirmed"] is False and ev_a04["confirmed_first_pass"] is False, str(ev_a04))

            # A05: Acceptance with explicit None fields
            ev_a05 = _evaluate_acceptance_state(
                outcome="FIRST_PASS_ACCEPTED", delivery_status="DELIVERED",
                direct_payload={"outcome": "FIRST_PASS_ACCEPTED", "acceptance": {
                    "provenance": "runtime_attested", "attested_by": None,
                    "confirmed_after_delivery": None, "pertinent_to_result": None,
                }},
                acceptance_verifier=_sim_external_verifier,
            )
            record(results, "A05", ev_a05["human_acceptance_confirmed"] is False and ev_a05["confirmed_first_pass"] is False, str(ev_a05))

            # A06: All booleans True + model actor_type or compiled without external channel
            ev_a06_no_ver = _evaluate_acceptance_state(
                outcome="FIRST_PASS_ACCEPTED", delivery_status="DELIVERED",
                direct_payload={"outcome": "FIRST_PASS_ACCEPTED", "acceptance": {
                    "provenance": "runtime_attested", "attested_by": "sim_host_approval_channel",
                    "confirmed_after_delivery": True, "pertinent_to_result": True,
                }},
                acceptance_verifier=None,
            )
            ev_a06_model_actor = _evaluate_acceptance_state(
                outcome="FIRST_PASS_ACCEPTED", delivery_status="DELIVERED",
                direct_payload={"outcome": "FIRST_PASS_ACCEPTED", "acceptance": {
                    "provenance": "runtime_attested", "attested_by": "sim_host_approval_channel",
                    "confirmed_after_delivery": True, "pertinent_to_result": True, "actor_type": "model",
                }},
                acceptance_verifier=_sim_external_verifier,
            )
            record(results, "A06", ev_a06_no_ver["human_acceptance_confirmed"] is False and ev_a06_model_actor["human_acceptance_confirmed"] is False, f"{ev_a06_no_ver} | {ev_a06_model_actor}")

            # A07: Acceptance with delivery_status=NOT_PRODUCED -> ACCEPTANCE_CONTRADICTS_DELIVERY even with verifier!
            r_a07 = v.start_run(project_id="A", task_family="a07", description="A07")["run_id"]
            v.close_run(r_a07, outcome="FIRST_PASS_ACCEPTED", delivery_status="NOT_PRODUCED", acceptance={
                "provenance": "runtime_attested", "attested_by": "sim_host_approval_channel",
                "confirmed_after_delivery": True, "pertinent_to_result": True,
            })
            v.close()
            v_ver = AWAVault(cfg, acceptance_verifier=_sim_external_verifier)
            try:
                v_ver.rebuild_cache()
                q_a07 = v_ver.query_context(task_family="a07")["relevant_runs"][0]
                record(results, "A07", q_a07["human_acceptance_confirmed"] is False and q_a07["acceptance_status"] == "ACCEPTANCE_CONTRADICTS_DELIVERY", str(q_a07))

                # A08: Acceptance with delivery_status=PRODUCED_NOT_DELIVERED
                r_a08 = v_ver.start_run(project_id="A", task_family="a08", description="A08")["run_id"]
                v_ver.close_run(r_a08, outcome="FIRST_PASS_ACCEPTED", delivery_status="PRODUCED_NOT_DELIVERED", acceptance={
                    "provenance": "runtime_attested", "attested_by": "sim_host_approval_channel",
                    "confirmed_after_delivery": True, "pertinent_to_result": True,
                })
                q_a08 = v_ver.query_context(task_family="a08")["relevant_runs"][0]
                record(results, "A08", q_a08["human_acceptance_confirmed"] is False and q_a08["acceptance_status"] == "ACCEPTANCE_CONTRADICTS_DELIVERY", str(q_a08))

                # A09: Acceptance declared BEFORE delivery (confirmed_at < delivered_at or confirmed_after_delivery=False)
                ev_a09 = _evaluate_acceptance_state(
                    outcome="FIRST_PASS_ACCEPTED", delivery_status="DELIVERED", delivered_at=TEST_TIMESTAMP_2,
                    direct_payload={"outcome": "FIRST_PASS_ACCEPTED", "acceptance": {
                        "provenance": "runtime_attested", "attested_by": "sim_host_approval_channel",
                        "confirmed_after_delivery": True, "pertinent_to_result": True, "confirmed_at": TEST_TIMESTAMP_EARLIER,
                    }},
                    acceptance_verifier=_sim_external_verifier,
                )
                record(results, "A09", ev_a09["human_acceptance_confirmed"] is False and ev_a09["acceptance_status"] == "ACCEPTANCE_BEFORE_DELIVERY", str(ev_a09))

                # A10: Feedback targeting another run/delivery
                ev_a10_run = _evaluate_acceptance_state(
                    run_id="R_01TARGET111111111111111111", outcome="FIRST_PASS_ACCEPTED", delivery_status="DELIVERED",
                    delivery_id="D1",
                    direct_payload={"outcome": "FIRST_PASS_ACCEPTED", "acceptance": {
                        "provenance": "runtime_attested", "attested_by": "sim_host_approval_channel",
                        "confirmed_after_delivery": True, "pertinent_to_result": True,
                        "target_run_id": "R_01OTHER2222222222222222222",
                    }},
                    acceptance_verifier=_sim_external_verifier,
                )
                ev_a10_del = _evaluate_acceptance_state(
                    run_id="R_01TARGET111111111111111111", outcome="FIRST_PASS_ACCEPTED", delivery_status="DELIVERED",
                    delivery_id="D1",
                    direct_payload={"outcome": "FIRST_PASS_ACCEPTED", "acceptance": {
                        "provenance": "runtime_attested", "attested_by": "sim_host_approval_channel",
                        "confirmed_after_delivery": True, "pertinent_to_result": True,
                        "delivery_id": "D_WRONG",
                    }},
                    acceptance_verifier=_sim_external_verifier,
                )
                record(results, "A10", ev_a10_run["acceptance_status"] == "ACCEPTANCE_TARGET_MISMATCH" and ev_a10_del["acceptance_status"] == "ACCEPTANCE_TARGET_MISMATCH", f"{ev_a10_run} | {ev_a10_del}")

                # A11: Acceptance after prior correction
                r_a11 = v_ver.start_run(project_id="A", task_family="a11", description="A11")["run_id"]
                _delivered_exec(v_ver, r_a11, "PA11")
                v_ver.close_run(r_a11, outcome="MINOR_CORRECTION", behavioral_signals=["correction_requested"])
                v_ver.record_feedback(r_a11, outcome="MINOR_CORRECTION", acceptance={
                    "provenance": "dedicated_human_mechanism", "attested_by": "sim_host_approval_channel",
                    "confirmed_after_delivery": True, "pertinent_to_result": True,
                })
                q_a11 = v_ver.query_context(task_family="a11")
                record(results, "A11", q_a11["relevant_runs"][0]["acceptance_status"] == "CONFIRMED_AFTER_CORRECTION" and q_a11["relevant_runs"][0]["human_acceptance_confirmed"] is True and q_a11["evaluative_run_counts"]["confirmed_first_pass_accepted_outcomes"] == 0, str(q_a11))

                # A12: Scope extension request -> BEHAVIORAL_EXTENSION_ONLY
                r_a12 = v_ver.start_run(project_id="A", task_family="a12", description="A12")["run_id"]
                _delivered_exec(v_ver, r_a12, "PA12")
                v_ver.close_run(r_a12, outcome="OUTCOME_UNKNOWN")
                v_ver.record_feedback(r_a12, scope_extension=True, notes="add PDF summary")
                q_a12 = v_ver.query_context(task_family="a12")
                record(results, "A12", q_a12["relevant_runs"][0]["acceptance_status"] == "BEHAVIORAL_EXTENSION_ONLY" and q_a12["evaluative_run_counts"]["negative_or_rework_outcomes"] == 0, str(q_a12))

                # A16: Simulated external trust-boundary confirmation succeeds when all conditions hold
                r_a16 = v_ver.start_run(project_id="A", task_family="a16", description="A16")["run_id"]
                _delivered_exec(v_ver, r_a16, "PA16", tv={"status": "PASSED", "method": "deterministic", "subject": "check16", "evidence": "ok"})
                v_ver.close_run(r_a16, outcome="FIRST_PASS_ACCEPTED", acceptance={
                    "provenance": "runtime_attested", "attested_by": "sim_host_approval_channel",
                    "confirmed_after_delivery": True, "pertinent_to_result": True,
                })
                q_a16 = v_ver.query_context(task_family="a16")
                record(results, "A16", q_a16["relevant_runs"][0]["acceptance_status"] == "CONFIRMED_HUMAN_ACCEPTED" and q_a16["relevant_runs"][0]["human_acceptance_confirmed"] is True and q_a16["evaluative_run_counts"]["confirmed_first_pass_accepted_outcomes"] == 1, str(q_a16))
            finally:
                v_ver.close()
            v = AWAVault(cfg)

            # A13: Pattern / Skill / Capability self-declaring runtime_attested without verifier -> blocked
            v.observe_pattern(
                pattern_id="pat_a13", version="1.0", task_family="a13", outcome="FIRST_PASS_ACCEPTED",
                acceptance={"provenance": "runtime_attested", "attested_by": "hook", "confirmed_after_delivery": True, "pertinent_to_result": True},
                notes="applies_when: x; scope: environment; observed: y; solution: z; evidence: e",
            )
            v.observe_skill(
                skill_id="sk_a13", version="1.0", task_family="a13", outcome="FIRST_PASS_ACCEPTED",
                acceptance={"provenance": "dedicated_human_mechanism", "attested_by": "ui", "confirmed_after_delivery": True, "pertinent_to_result": True},
                notes="applies_when: x; scope: environment; observed: y; solution: z; evidence: e",
            )
            v.observe_capability(
                resource_id="res_a13", task_family="a13", capability="batching",
                assessment="EFFECTIVE", confidence="HIGH", evidence_type="synthetic",
                outcome="FIRST_PASS_ACCEPTED",
                acceptance={"provenance": "runtime_attested", "attested_by": "hook", "confirmed_after_delivery": True, "pertinent_to_result": True},
            )
            l_a13 = [x for x in v.query_context(task_family="a13", query="a13")["environment_lessons"] if x.get("task_family") == "a13"]
            cap_sql_a13 = v.resource_observations(task_family="a13")[0]
            ro_a13 = ReadOnlyVaultReader(vault_root=base / "v_a", device_id="DEV-A", environment_id="env-a", isolated_root=base)
            cap_ro_a13 = ro_a13.query_context(task_family="a13")["resource_observations"][0]
            record(
                results, "A13",
                len(l_a13) == 2
                and all(not x["human_acceptance_confirmed"] and not x["fast_path_eligible"] and x["acceptance_status"] == "UNVERIFIED_ATTESTATION_CLAIM" for x in l_a13)
                and cap_sql_a13.get("human_acceptance_confirmed") is False
                and cap_ro_a13.get("human_acceptance_confirmed") is False
                and cap_sql_a13.get("acceptance_status") == cap_ro_a13.get("acceptance_status") == "UNVERIFIED_ATTESTATION_CLAIM",
                f"lessons={l_a13} cap_sql={cap_sql_a13} cap_ro={cap_ro_a13}",
            )

            # A14: Technically verified lesson with check+evidence, no human acceptance -> retrievable, technical_verified=True, human_acceptance_confirmed=False
            v.observe_pattern(
                pattern_id="pat_a14", version="1.0", task_family="a14", outcome="OUTCOME_UNKNOWN",
                technical_verification={"status": "PASSED", "method": "deterministic", "subject": "hash_check", "evidence": "0 duplicates left"},
                notes="applies_when: dupes; scope: environment; observed: o; solution: s; evidence: hash_check",
            )
            l_a14 = v.query_context(task_family="a14", query="pat_a14")["environment_lessons"]
            record(results, "A14", len(l_a14) == 1 and l_a14[0]["technical_verified"] is True and l_a14[0]["human_acceptance_confirmed"] is False and l_a14[0]["fast_path_eligible"] is False, str(l_a14))

            # A15: Legacy 0.7.1 event preserved without retroactive promotion
            rh = v.start_run(project_id="HIST", task_family="a15", description="legacy")["run_id"]
            v.write_event("run.execution", run_id=rh, architect_version="0.7.1", payload={"tool": "python", "result": "ok"})
            v.write_event("run.closed", run_id=rh, architect_version="0.7.1", payload={"outcome": "FIRST_PASS_ACCEPTED"})
            q_a15 = v.query_context(task_family="a15")
            record(results, "A15", q_a15["relevant_runs"][0]["acceptance_status"] == "HISTORICAL_UNVERIFIED_ACCEPTANCE" and q_a15["evaluative_run_counts"]["historical_unverified_positive_outcomes"] == 1 and q_a15["evaluative_run_counts"]["confirmed_human_accepted_outcomes"] == 0, str(q_a15))

            # A17: 4+ self-declared / model_reported / verifiable_source runs never promote counters or maturity (SQLite & ReadOnly parity)
            for idx, prov in enumerate(["runtime_attested", "dedicated_human_mechanism", "model_reported", "verifiable_source"]):
                rx = v.start_run(project_id="A17", task_family="a17", description=f"unver {idx}")["run_id"]
                _delivered_exec(v, rx, f"PA17_{idx}", tv={"status": "PASSED", "method": "deterministic", "subject": "c", "evidence": "ok"})
                acc_p: Dict[str, Any] = {"provenance": prov, "confirmed_after_delivery": True, "pertinent_to_result": True}
                if prov == "verifiable_source":
                    acc_p["source_ref"] = f"ticket:{idx}"
                else:
                    acc_p["attested_by"] = "claimed"
                v.close_run(rx, outcome="FIRST_PASS_ACCEPTED", acceptance=acc_p)
            c_a17 = v.query_context(task_family="a17")["evaluative_run_counts"]
            ro_a = ReadOnlyVaultReader(vault_root=base / "v_a", device_id="DEV-A", environment_id="env-a", isolated_root=base)
            c_a17_ro = ro_a.query_context(task_family="a17")["evaluative_run_counts"]
            record(
                results, "A17",
                c_a17 == c_a17_ro
                and c_a17["confirmed_human_accepted_outcomes"] == 0
                and c_a17["verified_positive_outcomes"] == 0
                and c_a17["indicative_sample_maturity"] is False
                and c_a17["human_acceptance_maturity"] is False
                and c_a17.get("source_referenced_acceptance_outcomes") == 1,
                f"sql={c_a17} ro={c_a17_ro}",
            )
        finally:
            v.close()

        # A02/A03 via CLI too (CLI has no external attestor -> never confirms human acceptance)
        cli_env = dict(os.environ, AWA_CONFIG_PATH=str(base / "cfg_a.json"), AWA_ISOLATED_ROOT=str(base))
        p_rs = subprocess.run(cli_cmd := (CLI + ["run-start", "--task-family", "cli_a", "--description", "cli accept test"]), env=cli_env, capture_output=True, text=True, check=True)
        rid_cli = json.loads(p_rs.stdout)["run_id"]
        subprocess.run(CLI + ["run-close", rid_cli, "--outcome", "FIRST_PASS_ACCEPTED", "--delivery-status", "DELIVERED", "--acceptance-provenance", "runtime_attested", "--attested-by", "claimed", "--confirmed-after-delivery", "--pertinent-to-result"], env=cli_env, capture_output=True, text=True, check=True)
        q_cli = json.loads(subprocess.run(CLI + ["--read-only", "query-context", "--task-family", "cli_a"], env=cli_env, capture_output=True, text=True, check=True).stdout)
        record(results, "A02-CLI", q_cli["relevant_runs"][0]["human_acceptance_confirmed"] is False and q_cli["relevant_runs"][0]["acceptance_status"] == "UNVERIFIED_ATTESTATION_CLAIM", str(q_cli["relevant_runs"][0]))

    # =========================================================================
    # GROUP B (B01-B17): Separation of execution, output, delivery, verification
    # =========================================================================
    # B01: COMPLETED without output info -> output=UNKNOWN, delivery=UNKNOWN, tv=UNAVAILABLE
    b01 = _extract_execution_delivery_verification({"execution_status": "COMPLETED"})
    record(results, "B01", b01[0] == "COMPLETED" and b01[1] == "UNKNOWN" and b01[2]["status"] == "UNAVAILABLE" and b01[3] == "UNKNOWN", str(b01))

    # B02: COMPLETED + output_produced=True without delivery -> delivery=UNKNOWN (NOT DELIVERED, NOT PRODUCED_NOT_DELIVERED), tv=UNAVAILABLE
    b02 = _extract_execution_delivery_verification({"verification_results": {"execution_status": "COMPLETED", "output_produced": True}})
    record(results, "B02", b02[0] == "COMPLETED" and b02[1] == "UNKNOWN" and b02[2]["status"] == "UNAVAILABLE" and b02[2]["verified"] is False and b02[3] == "PRODUCED", str(b02))

    # B03: output_produced=True + explicit PRODUCED_NOT_DELIVERED
    b03 = _extract_execution_delivery_verification({"execution_status": "COMPLETED", "output_produced": True, "delivery_status": "PRODUCED_NOT_DELIVERED"})
    record(results, "B03", b03[1] == "PRODUCED_NOT_DELIVERED" and b03[3] == "PRODUCED", str(b03))

    # B04: DELIVERED without verification
    b04 = _extract_execution_delivery_verification({"execution_status": "COMPLETED", "output_produced": True, "delivery_status": "DELIVERED"})
    record(results, "B04", b04[1] == "DELIVERED" and b04[2]["status"] == "UNAVAILABLE" and b04[2]["verified"] is False, str(b04))

    # B05: Verified (check+evidence) NOT yet delivered
    b05 = _extract_execution_delivery_verification({
        "execution_status": "COMPLETED", "output_produced": True, "delivery_status": "PRODUCED_NOT_DELIVERED",
        "technical_verification": {"status": "PASSED", "method": "deterministic", "subject": "tests", "evidence": "exit 0"},
    })
    record(results, "B05", b05[1] == "PRODUCED_NOT_DELIVERED" and b05[2]["status"] == "PASSED" and b05[2]["verified"] is True, str(b05))

    # B06: Delivered and verified without human feedback -> PASSED, NO_HUMAN_FEEDBACK
    b06_tv = b05[2]
    b06_acc = _evaluate_acceptance_state(outcome="OUTCOME_UNKNOWN", delivery_status="DELIVERED", technical_status=b06_tv["status"])
    record(results, "B06", b06_tv["status"] == "PASSED" and b06_acc["acceptance_status"] == "NO_HUMAN_FEEDBACK" and b06_acc["human_acceptance_confirmed"] is False, str(b06_acc))

    # B07: method=unavailable with status=PASSED -> UNAVAILABLE, verified=False
    b07 = _extract_execution_delivery_verification({"technical_verification": {"status": "PASSED", "method": "unavailable", "subject": "x", "evidence": "y"}})
    record(results, "B07", b07[2]["status"] == "UNAVAILABLE" and b07[2]["verified"] is False, str(b07[2]))

    # B08: method omitted with status=PASSED -> UNAVAILABLE, verified=False
    b08 = _extract_execution_delivery_verification({"technical_verification": {"status": "PASSED"}})
    record(results, "B08", b08[2]["status"] == "UNAVAILABLE" and b08[2]["verified"] is False, str(b08[2]))

    # B09: Claimed deterministic / human without check or supporting evidence -> REPORTED_UNVERIFIABLE, verified=False
    b09a = _extract_execution_delivery_verification({"technical_verification": {"status": "PASSED", "method": "deterministic"}})
    b09b = _extract_execution_delivery_verification({"technical_verification": {"status": "PASSED", "method": "independent_agent", "subject": "peer"}})
    record(results, "B09", b09a[2]["status"] == "REPORTED_UNVERIFIABLE" and b09a[2]["verified"] is False and b09b[2]["status"] == "REPORTED_UNVERIFIABLE" and b09b[2]["verified"] is False, f"{b09a[2]} | {b09b[2]}")

    # B10: model_self_check properly qualified
    b10 = _extract_execution_delivery_verification({"technical_verification": {"status": "PASSED", "method": "model_self_check", "subject": "self_review", "evidence": "reviewed"}})
    record(results, "B10", b10[2]["independent"] is False and b10[2]["verified"] is False and "self_check_not_independent" in b10[2]["limits"], str(b10[2]))

    # B11: Deterministic verification supported by identifiable check + results -> verified=True, qualification=DETERMINISTIC_SUPPORTED, independent=False (unless externally attested)
    b11 = _extract_execution_delivery_verification({"technical_verification": {"status": "PASSED", "method": "deterministic", "subject": "checksum_suite", "evidence": "90/90 exact match"}})
    record(results, "B11", b11[2]["status"] == "PASSED" and b11[2]["verified"] is True and b11[2].get("evidence_supported") is True, str(b11[2]))

    # B12: Partially executed with some units produced -> NOT inferred as COMPLETED
    b12 = _extract_execution_delivery_verification({
        "execution_status": "PARTIAL",
        "executed_units": [{"exec_id": "E1", "linked_step_ids": ["S1"], "relation_to_plan": "1:1", "actual_units": {"logical_units": 5}}],
    })
    record(results, "B12", b12[0] == "PARTIAL" and b12[3] == "PARTIAL" and b12[1] == "UNKNOWN", str(b12))

    # B13: Tool present without completion evidence -> execution_status=UNKNOWN
    b13 = _extract_execution_delivery_verification({"tool": "python"})
    record(results, "B13", b13[0] == "UNKNOWN" and b13[1] == "UNKNOWN" and b13[3] == "UNKNOWN", str(b13))

    # B14: Positive quantitative reconciliation (90/90) with technical_verification UNAVAILABLE
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        cfg = AWAConfig(mode="LOCAL", vault_root=str(base / "v_b"), device_id="DB", environment_id="eb",
                        config_path=base / "cfg_b.json", cache_db=str(base / "cb.db"), isolated_root=str(base))
        cfg.save()
        vb = AWAVault(cfg)
        try:
            r_b14 = vb.start_run(project_id="B", task_family="b14", description="90 tickets")["run_id"]
            vb.recommend(r_b14, {"plan_id": "PB14", "reconciliation_level": "STEP_RECONCILED", "planned_steps": [{"step_id": "S1", "planned_units": {"logical_units": 90}}]})
            vb.record_execution(r_b14, {
                "reconciles_plan_id": "PB14", "reconciliation_level": "STEP_RECONCILED",
                "execution_status": "COMPLETED", "output_produced": True, "delivery_status": "DELIVERED",
                "executed_units": [{"exec_id": "E1", "linked_step_ids": ["S1"], "relation_to_plan": "1:1", "actual_units": {"logical_units": 90, "delivered_units": 90}}],
                "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "90/90", "execution_status": "COMPLETED"},
            })
            vb.close_run(r_b14, outcome="OUTCOME_UNKNOWN")
            q14 = vb.query_context(task_family="b14")["relevant_runs"][0]
            record(results, "B14", q14["reconciliation_status"] == "VERIFIED" and q14["technical_status"] == "UNAVAILABLE", str(q14))

            # B15: Contradiction output_produced=False & delivery_status=DELIVERED
            b15 = _extract_execution_delivery_verification({"execution_status": "COMPLETED", "output_produced": False, "delivery_status": "DELIVERED"})
            record(results, "B15", b15[1] == "CONTRADICTORY", str(b15))

            # B16: Contradiction technical_verification=FAILED vs positive COMPLETED / FIRST_PASS_ACCEPTED -> never verified positive
            r_b16 = vb.start_run(project_id="B", task_family="b16", description="B16")["run_id"]
            _delivered_exec(vb, r_b16, "PB16", tv={"status": "FAILED", "method": "deterministic", "subject": "tests", "evidence": "3 failing assertions"})
            vb.close()
            vb_ver = AWAVault(cfg, acceptance_verifier=_sim_external_verifier)
            try:
                vb_ver.close_run(r_b16, outcome="FIRST_PASS_ACCEPTED", acceptance={
                    "provenance": "runtime_attested", "attested_by": "sim_host_approval_channel",
                    "confirmed_after_delivery": True, "pertinent_to_result": True,
                })
                q16 = vb_ver.query_context(task_family="b16")
                record(results, "B16", q16["relevant_runs"][0]["technical_status"] == "FAILED" and q16["evaluative_run_counts"]["verified_positive_outcomes"] == 0, str(q16))
            finally:
                vb_ver.close()
            vb = AWAVault(cfg)

            # B17: Historical 0.7.1 event compatibility
            r_b17 = vb.start_run(project_id="B", task_family="b17", description="legacy B17")["run_id"]
            vb.write_event("run.execution", run_id=r_b17, architect_version="0.7.1", payload={"tool": "python", "result": "ok"})
            vb.write_event("run.closed", run_id=r_b17, architect_version="0.7.1", payload={"outcome": "FIRST_PASS_ACCEPTED"})
            q17 = vb.query_context(task_family="b17")["relevant_runs"][0]
            record(results, "B17", q17["reconciliation_status"] == "HISTORICAL_UNVERIFIED" and q17["acceptance_status"] == "HISTORICAL_UNVERIFIED_ACCEPTANCE", str(q17))
        finally:
            vb.close()

    # =========================================================================
    # GROUP C (C01-C15): Multi-event R1 preservation & state folding
    # =========================================================================
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        cfg = AWAConfig(mode="LOCAL", vault_root=str(base / "v_c"), device_id="DC", environment_id="ec",
                        config_path=base / "cfg_c.json", cache_db=str(base / "cc.db"), isolated_root=str(base))
        cfg.save()
        v = AWAVault(cfg, acceptance_verifier=_sim_external_verifier)
        try:
            # C01: Technical close followed by used_as_base preserves COMPLETED/DELIVERED/PASSED!
            r_c1 = v.start_run(project_id="C", task_family="c01", description="C01")["run_id"]
            _delivered_exec(v, r_c1, "PC1", tv={"status": "PASSED", "method": "deterministic", "subject": "check1", "evidence": "0 errors"})
            init_ev1 = v.close_run(r_c1, outcome="OUTCOME_UNKNOWN", execution_status="COMPLETED", delivery_status="DELIVERED",
                                   technical_verification={"status": "PASSED", "method": "deterministic", "subject": "check1", "evidence": "0 errors"})
            init_file1 = next((base / "v_c" / "events").rglob(f"{init_ev1['event_id']}__*.json"))
            init_bytes1 = init_file1.read_bytes()
            fb1 = v.record_feedback(r_c1, outcome="OUTCOME_UNKNOWN", behavioral_signals=["used_as_base"])
            q_c1 = v.query_context(task_family="c01")["relevant_runs"][0]
            record(results, "C01", q_c1["execution_status"] == "COMPLETED" and q_c1["delivery_status"] == "DELIVERED" and q_c1["technical_status"] == "PASSED" and q_c1["acceptance_status"] == "BEHAVIORAL_SIGNAL_ONLY", str(q_c1))

            # C02: Technical close followed by scope_extension_requested preserves technical/delivery
            fb2 = v.record_feedback(r_c1, scope_extension=True, notes="add CSV export")
            q_c2 = v.query_context(task_family="c01")["relevant_runs"][0]
            record(results, "C02", q_c2["execution_status"] == "COMPLETED" and q_c2["delivery_status"] == "DELIVERED" and q_c2["technical_status"] == "PASSED" and q_c2["acceptance_status"] == "BEHAVIORAL_EXTENSION_ONLY", str(q_c2))

            # C03: Technical close followed by explicit acceptance preserves COMPLETED/DELIVERED/PASSED
            v.record_feedback(r_c1, outcome="FIRST_PASS_ACCEPTED", acceptance={
                "provenance": "runtime_attested", "attested_by": "sim_host_approval_channel",
                "confirmed_after_delivery": True, "pertinent_to_result": True,
            })
            q_c3 = v.query_context(task_family="c01")["relevant_runs"][0]
            record(results, "C03", q_c3["execution_status"] == "COMPLETED" and q_c3["delivery_status"] == "DELIVERED" and q_c3["technical_status"] == "PASSED" and q_c3["acceptance_status"] == "CONFIRMED_HUMAN_ACCEPTED", str(q_c3))

            # C04: 3+ consecutive feedbacks preserve technical/delivery states and outcome_history
            record(results, "C04", len(q_c3["outcome_history"]) == 4 and q_c3["technical_status"] == "PASSED", str(q_c3["outcome_history"]))

            # C14: Original historical event JSON unchanged byte-for-byte
            record(results, "C14", init_file1.read_bytes() == init_bytes1, "historical byte parity check")

            # C05, C06, C07, C08: Technical close -> correction -> new delivery WITHOUT check -> new check
            r_c5 = v.start_run(project_id="C", task_family="c05", description="C05-C08")["run_id"]
            _delivered_exec(v, r_c5, "PC5", tv={"status": "PASSED", "method": "deterministic", "subject": "v1_check", "evidence": "v1 ok"}, delivery_id="D1")
            v.close_run(r_c5, outcome="OUTCOME_UNKNOWN")
            v.record_feedback(r_c5, outcome="MINOR_CORRECTION", behavioral_signals=["correction_requested"], notes="fix column name")
            q_c5 = v.query_context(task_family="c05")["relevant_runs"][0]
            record(results, "C05", q_c5["delivery_status"] == "DELIVERED" and q_c5["technical_status"] == "PASSED" and q_c5["outcome"] == "MINOR_CORRECTION", str(q_c5))

            # C06 & C07: New delivery D2 WITHOUT new technical verification -> STALE_PRIOR_DELIVERY (v1 check NOT carried over!)
            v.record_feedback(r_c5, outcome="OUTCOME_UNKNOWN", execution_status="COMPLETED", output_produced=True,
                              delivery_status="DELIVERED", delivery_id="D2", new_delivery=True, notes="redelivered fixed column")
            q_c67 = v.query_context(task_family="c05")["relevant_runs"][0]
            record(results, "C06", q_c67.get("delivery_version", 1) >= 2 and q_c67["delivery_status"] == "DELIVERED", str(q_c67))
            record(results, "C07", q_c67["technical_status"] == "STALE_PRIOR_DELIVERY" and q_c67.get("technical_verification", {}).get("verified") is False, str(q_c67))

            # C08: New delivery D2 WITH new verification -> PASSED on D2
            v.record_feedback(r_c5, outcome="OUTCOME_UNKNOWN", delivery_id="D2",
                              technical_verification={"status": "PASSED", "method": "deterministic", "subject": "v2_check", "evidence": "v2 ok"})
            q_c8 = v.query_context(task_family="c05")["relevant_runs"][0]
            record(results, "C08", q_c8["technical_status"] == "PASSED" and q_c8.get("technical_verification", {}).get("subject") == "v2_check", str(q_c8))

            # C15: Confirmation after correction cannot become FIRST_PASS_ACCEPTED
            rejected_fp = False
            try:
                v.record_feedback(r_c5, outcome="FIRST_PASS_ACCEPTED", acceptance={
                    "provenance": "dedicated_human_mechanism", "attested_by": "sim_host_approval_channel",
                    "confirmed_after_delivery": True, "pertinent_to_result": True,
                })
            except ValueError:
                rejected_fp = True
            v.record_feedback(r_c5, outcome="MINOR_CORRECTION", acceptance={
                "provenance": "dedicated_human_mechanism", "attested_by": "sim_host_approval_channel",
                "confirmed_after_delivery": True, "pertinent_to_result": True,
            })
            q_c15 = v.query_context(task_family="c05")["relevant_runs"][0]
            record(results, "C15", rejected_fp and q_c15["acceptance_status"] == "CONFIRMED_AFTER_CORRECTION" and q_c15["confirmed_first_pass"] is False, str(q_c15))

            # C09: Negative feedback after positive feedback supersedes positive acceptance
            r_c9 = v.start_run(project_id="C", task_family="c09", description="C09")["run_id"]
            _delivered_exec(v, r_c9, "PC9", tv={"status": "PASSED", "method": "deterministic", "subject": "c9", "evidence": "ok"})
            v.close_run(r_c9, outcome="FIRST_PASS_ACCEPTED", acceptance={
                "provenance": "runtime_attested", "attested_by": "sim_host_approval_channel",
                "confirmed_after_delivery": True, "pertinent_to_result": True,
            })
            v.record_feedback(r_c9, outcome="FAILED", behavioral_signals=["explicit_rejection"], notes="actually wrong currency")
            q_c9 = v.query_context(task_family="c09")["relevant_runs"][0]
            record(results, "C09", q_c9["acceptance_status"] == "REJECTED" and q_c9["human_acceptance_confirmed"] is False, str(q_c9))

            # C10: Explicit justified rectification updates prior erroneous delivery qualification
            r_c10 = v.start_run(project_id="C", task_family="c10", description="C10")["run_id"]
            _delivered_exec(v, r_c10, "PC10")
            v.close_run(r_c10, outcome="OUTCOME_UNKNOWN", execution_status="COMPLETED", delivery_status="DELIVERED")
            v.record_feedback(r_c10, outcome="OUTCOME_UNKNOWN", delivery_status="PRODUCED_NOT_DELIVERED",
                              rectification={"reason": "export email bounced"})
            q_c10 = v.query_context(task_family="c10")["relevant_runs"][0]
            record(results, "C10", q_c10["delivery_status"] == "PRODUCED_NOT_DELIVERED", str(q_c10))

            # C11: Retraction of an intermediate feedback event restores pre-feedback state
            r_c11 = v.start_run(project_id="C", task_family="c11", description="C11")["run_id"]
            _delivered_exec(v, r_c11, "PC11", tv={"status": "PASSED", "method": "deterministic", "subject": "c11", "evidence": "ok"})
            v.close_run(r_c11, outcome="OUTCOME_UNKNOWN")
            ev_bad_fb = v.record_feedback(r_c11, outcome="FAILED", behavioral_signals=["explicit_rejection"], notes="mistaken run id")
            v.retract(ev_bad_fb["event_id"], reason="wrong run closed")
            q_c11 = v.query_context(task_family="c11")["relevant_runs"][0]
            record(results, "C11", q_c11["outcome"] == "OUTCOME_UNKNOWN" and q_c11["acceptance_status"] == "NO_HUMAN_FEEDBACK" and q_c11["technical_status"] == "PASSED", str(q_c11))

            # C12 & C13: Full cache rebuild & exact parity across SQLite query_context, recent-runs, ReadOnlyVaultReader
            before_reb = v.query_context(task_family="c05")
            v.compact()
            recent_runs = {x["run_id"]: x for x in json.loads((base / "v_c" / "index" / "recent-runs.json").read_text(encoding="utf-8"))}
            v.rebuild_cache()
            after_reb = v.query_context(task_family="c05")
            ro_c = ReadOnlyVaultReader(vault_root=base / "v_c", device_id="DC", environment_id="ec",
                                       isolated_root=base, acceptance_verifier=_sim_external_verifier)
            ro_c05 = ro_c.query_context(task_family="c05")
            record(results, "C12", before_reb["relevant_runs"] == after_reb["relevant_runs"] and before_reb["evaluative_run_counts"] == after_reb["evaluative_run_counts"], "rebuild parity")
            ro_item = ro_c05["relevant_runs"][0]
            sql_item = after_reb["relevant_runs"][0]
            rec_item = recent_runs[r_c5]
            parity_ok = (
                ro_item["execution_status"] == sql_item["execution_status"] == rec_item["execution_status"]
                and ro_item["delivery_status"] == sql_item["delivery_status"] == rec_item["delivery_status"]
                and ro_item["technical_status"] == sql_item["technical_status"] == rec_item["technical_status"]
                and ro_item["acceptance_status"] == sql_item["acceptance_status"] == rec_item["acceptance_status"]
                and ro_item["human_acceptance_confirmed"] == sql_item["human_acceptance_confirmed"] == rec_item["human_acceptance_confirmed"]
                and ro_c05["evaluative_run_counts"] == after_reb["evaluative_run_counts"]
            )
            record(results, "C13", parity_ok, f"ro={ro_item} sql={sql_item} recent={rec_item}")
        finally:
            v.close()

    # =========================================================================
    # GROUP D (D01-D18): Centralized --read-only CLI gate & isolation perimeter
    # =========================================================================
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        fake_home = base / "fake_home"
        fake_home.mkdir()
        clean_env = {k: v for k, v in os.environ.items() if k not in ("AWA_CONFIG_PATH", "AWA_ISOLATED_ROOT", "AWA_ENVIRONMENT_ID", "AWA_DEVICE_ID")}
        clean_env["HOME"] = str(fake_home)
        clean_env["USERPROFILE"] = str(fake_home)

        box = base / "box"
        box.mkdir()
        iso_env = {**clean_env, "AWA_CONFIG_PATH": str(box / "cfg.json"), "AWA_ISOLATED_ROOT": str(box)}

        # D01-D04: --read-only with init-local & init-shared (before AND after!)
        ro_init_dir = base / "ro_init"
        ro_init_dir.mkdir()
        snap_before_init = _snapshot_tree(ro_init_dir)
        d01 = subprocess.run(CLI + ["--read-only", "--config", str(ro_init_dir / "c1.json"), "init-local", "--device-id", "D", "--environment-id", "e", "--vault", str(ro_init_dir / "v1")], env=clean_env, capture_output=True, text=True)
        d02 = subprocess.run(CLI + ["init-local", "--read-only", "--config", str(ro_init_dir / "c2.json"), "--device-id", "D", "--environment-id", "e", "--vault", str(ro_init_dir / "v2")], env=clean_env, capture_output=True, text=True)
        d03 = subprocess.run(CLI + ["--read-only", "--config", str(ro_init_dir / "c3.json"), "init-shared", "--device-id", "D", "--environment-id", "e", "--vault", str(ro_init_dir / "v3")], env=clean_env, capture_output=True, text=True)
        d04 = subprocess.run(CLI + ["init-shared", "--read-only", "--config", str(ro_init_dir / "c4.json"), "--device-id", "D", "--environment-id", "e", "--vault", str(ro_init_dir / "v4")], env=clean_env, capture_output=True, text=True)
        record(results, "D01", d01.returncode == 2 and not (ro_init_dir / "c1.json").exists(), d01.stderr)
        record(results, "D02", d02.returncode == 2 and not (ro_init_dir / "c2.json").exists(), d02.stderr)
        record(results, "D03", d03.returncode == 2 and not (ro_init_dir / "c3.json").exists(), d03.stderr)
        record(results, "D04", d04.returncode == 2 and not (ro_init_dir / "c4.json").exists(), d04.stderr)

        # Initialize real isolated box cleanly, create 1 run, then test EVERY mutating command under --read-only (before & after) + audit invariance!
        subprocess.run(CLI + ["init-local", "--device-id", "D", "--environment-id", "e"], env=iso_env, capture_output=True, text=True, check=True)
        r_d = json.loads(subprocess.run(CLI + ["run-start", "--task-family", "d_tf", "--description", "test D"], env=iso_env, capture_output=True, text=True, check=True).stdout)["run_id"]
        ev_sample = next((box / "vault" / "events").rglob("*.json"))
        snap_before_mut = _snapshot_tree(box)
        snap_home_before = _snapshot_tree(fake_home)

        mut_cmds = [
            ["compact"], ["rebuild-cache"], ["probe"],
            ["run-start", "--description", "nope"],
            ["run-recommend", r_d, "--json", "{}"],
            ["run-execution", r_d, "--json", "{}"],
            ["run-reroute", r_d, "--json", "{}"],
            ["run-close", r_d, "--outcome", "OUTCOME_UNKNOWN"],
            ["record-feedback", r_d, "--notes", "nope"],
            ["close-latest", "--outcome", "OUTCOME_UNKNOWN"],
            ["observe-capability", "--resource-id", "x", "--capability", "y", "--assessment", "ok", "--confidence", "high", "--evidence-type", "test"],
            ["observe-skill", "--skill-id", "x", "--version", "1", "--outcome", "OUTCOME_UNKNOWN"],
            ["observe-pattern", "--pattern-id", "x", "--version", "1", "--outcome", "OUTCOME_UNKNOWN"],
            ["retract", "01M9TESTSENTINEL000000000001", "--reason", "nope"],
        ]
        mut_fail = []
        for mc in mut_cmds:
            pa = subprocess.run(CLI + ["--read-only"] + mc, env=iso_env, capture_output=True, text=True)
            pb = subprocess.run(CLI + [mc[0], "--read-only"] + mc[1:], env=iso_env, capture_output=True, text=True)
            if pa.returncode != 2 or pb.returncode != 2:
                mut_fail.append((mc[0], pa.returncode, pb.returncode))
        record(results, "D05", not mut_fail, f"non-rejected mutating cmds under --read-only: {mut_fail}")
        record(results, "D07", _snapshot_tree(ro_init_dir) == snap_before_init and _snapshot_tree(box) == snap_before_mut, "no write occurred before rejection")
        record(results, "D08", _snapshot_tree(box) == snap_before_mut and _snapshot_tree(fake_home) == snap_home_before, "post-attempt tree snapshot invariant")

        # D06: ALL allowed consultation commands succeed under --read-only (zero writes)
        ro_cmds = [
            ["status"], ["pending"], ["env-list"], ["retracted"], ["query-context", "--task-family", "d_tf"],
            ["validate-event", str(ev_sample)],
        ]
        ro_fail = []
        for rc in ro_cmds:
            pa = subprocess.run(CLI + ["--read-only"] + rc, env=iso_env, capture_output=True, text=True)
            pb = subprocess.run(CLI + [rc[0], "--read-only"] + rc[1:], env=iso_env, capture_output=True, text=True)
            if pa.returncode != 0 or pb.returncode != 0:
                ro_fail.append((rc[0], pa.returncode, pb.returncode, pa.stderr, pb.stderr))
        record(results, "D06", not ro_fail and _snapshot_tree(box) == snap_before_mut, f"ro failures: {ro_fail}")

        # D09: Legitimate alternative config (AWA_CONFIG_PATH alone, NO AWA_ISOLATED_ROOT) pointing to external shared vault
        ext_shared_vault = base / "ext_shared_vault"
        ext_shared_cache = base / "ext_shared_cache" / "c.db"
        alt_cfg = base / "alt_cfg" / "cfg.json"
        alt_env = {**clean_env, "AWA_CONFIG_PATH": str(alt_cfg)}
        subprocess.run(CLI + ["init-shared", "--device-id", "D", "--environment-id", "alt", "--vault", str(ext_shared_vault), "--cache-db", str(ext_shared_cache)],
                       env=alt_env, capture_output=True, text=True, check=True)
        p_d09 = subprocess.run(CLI + ["status"], env=alt_env, capture_output=True, text=True, check=True)
        d09_j = json.loads(p_d09.stdout)
        record(results, "D09", d09_j["isolation_mode"] == "ORDINARY" and d09_j.get("config_selection_mode") == "ALTERNATIVE_CONFIG" and d09_j["perimeter_enforced"] is False, str(d09_j))

        # D10: Alternative config WITH explicit isolation active -> ISOLATED + diagnostic fields present
        p_d10 = subprocess.run(CLI + ["--read-only", "status"], env=iso_env, capture_output=True, text=True, check=True)
        d10_j = json.loads(p_d10.stdout)
        req_diag = {"config_path", "isolated_root", "perimeter_enforced", "vault_root", "index_root", "read_only", "child_process_propagation"}
        record(results, "D10", d10_j["isolation_mode"] == "ISOLATED" and d10_j["perimeter_enforced"] is True and req_diag.issubset(d10_j), str(d10_j))

        # D11: Attempt external vault_root during isolation -> rejected
        p_d11 = subprocess.run(CLI + ["status", "--vault", str(ext_shared_vault)], env=iso_env, capture_output=True, text=True)
        record(results, "D11", p_d11.returncode == 2 and "outside isolated_root" in p_d11.stderr, p_d11.stderr)

        # D12: Attempt external cache_db during isolation -> rejected
        ext_cache_cfg = box / "ext_cache_cfg.json"
        ext_cache_cfg.write_text(json.dumps({"mode": "LOCAL", "vault_root": str(box / "vault"), "cache_db": str(ext_shared_cache), "device_id": "D", "environment_id": "e"}), encoding="utf-8")
        p_d12 = subprocess.run(CLI + ["--config", str(ext_cache_cfg), "status"], env={**clean_env, "AWA_ISOLATED_ROOT": str(box)}, capture_output=True, text=True)
        record(results, "D12", p_d12.returncode == 2 and "outside isolated_root" in p_d12.stderr, p_d12.stderr)

        # D13: Mid-session config switch pointing outside isolated box cannot disable isolation
        p_d13 = subprocess.run(CLI + ["--config", str(alt_cfg), "status"], env={**clean_env, "AWA_ISOLATED_ROOT": str(box)}, capture_output=True, text=True)
        record(results, "D13", p_d13.returncode == 2 and "outside isolated_root" in p_d13.stderr, p_d13.stderr)

        # D14: Missing/invalid isolated config never falls back to global; --allow-degraded works cleanly
        miss_env = {**clean_env, "AWA_ISOLATED_ROOT": str(base / "absent_iso")}
        p_d14_fail = subprocess.run(CLI + ["status"], env=miss_env, capture_output=True, text=True)
        p_d14_deg = subprocess.run(CLI + ["status", "--allow-degraded"], env=miss_env, capture_output=True, text=True, check=True)
        d14_j = json.loads(p_d14_deg.stdout)
        record(results, "D14", p_d14_fail.returncode == 2 and d14_j["degraded_mode"] is True and d14_j["fallback_to_global"] is False, str(d14_j))

        # D15: Child process propagation via AWAConfig.child_env()
        loaded_box = AWAConfig.load(box / "cfg.json", isolated_root=box)
        p_d15 = subprocess.run(CLI + ["status"], env=loaded_box.child_env(clean_env), cwd=str(fake_home), capture_output=True, text=True, check=True)
        d15_j = json.loads(p_d15.stdout)
        record(results, "D15", d15_j["isolation_mode"] == "ISOLATED" and Path(d15_j["vault_root"]).resolve() == (box / "vault").resolve(), str(d15_j))

        # D16: Coherence between docs/skills and actual runtime behavior
        skill_en = (ROOT / "SKILL.md").read_text(encoding="utf-8").lower()
        skill_it = (ROOT / "docs" / "it" / "SKILL_IT.md").read_text(encoding="utf-8").lower()
        pers_en = (ROOT / "references" / "persistence.md").read_text(encoding="utf-8").lower()
        pers_it = (ROOT / "docs" / "it" / "references" / "persistence.md").read_text(encoding="utf-8").lower()
        d16_ok = (
            "alternative configuration" in pers_en
            and "configurazione alternativa" in pers_it
            and "alternative config" in skill_en
            and "configurazione alternativa" in skill_it
            and "unverified_attestation_claim" in skill_en
        )
        record(results, "D16", d16_ok, "docs distinguish AWA_CONFIG_PATH alternative config vs AWA_ISOLATED_ROOT perimeter")

        # D17: Options before and after subcommand
        p17a = subprocess.run(CLI + ["--read-only", "--allow-degraded", "status"], env=miss_env, capture_output=True, text=True, check=True)
        p17b = subprocess.run(CLI + ["status", "--read-only", "--allow-degraded"], env=miss_env, capture_output=True, text=True, check=True)
        record(results, "D17", json.loads(p17a.stdout)["persistence_status"] == json.loads(p17b.stdout)["persistence_status"] == "UNAVAILABLE", "before/after option equivalence")

        # D18: Conflicting global vs subcommand options cannot weaken isolation (widening or config override)
        p18_widen = subprocess.run(CLI + ["--isolated-root", str(box), "status", "--isolated-root", str(base)], env=clean_env, capture_output=True, text=True)
        p18_cfg = subprocess.run(CLI + ["--config", str(box / "cfg.json"), "status", "--config", str(alt_cfg)], env=clean_env, capture_output=True, text=True)
        record(results, "D18", p18_widen.returncode == 2 and p18_cfg.returncode == 2, f"widen={p18_widen.stderr} | cfg={p18_cfg.stderr}")

    return results


def main() -> None:
    res = run_all_checks()
    if "--report-json" in sys.argv:
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return
    failed = [r for r in res if not r["ok"]]
    if failed:
        ids = [r["id"] for r in failed]
        raise AssertionError(f"Failed {len(failed)}/{len(res)} Block A.1 checks: {ids}\n" + "\n".join(f"{r['id']}: {r['detail']}" for r in failed[:10]))
    print(f"AWA v{VERSION} RC4 Block A.1 test ({len(res)} checks A01-D18): PASS")


if __name__ == "__main__":
    main()
