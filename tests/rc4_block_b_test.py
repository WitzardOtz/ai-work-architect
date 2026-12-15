#!/usr/bin/env python3
"""Deterministic validation suite for AWA 0.8.0 RC4 Block B (B1-B10, L1 only).

Stdlib only. Verifies:
- B1/B2/B3: DIRECT benchmark, aggregation, comparative budget, 5 dimensions, timing vs deferred/retrospective.
- B4/B5: Verification-cost exclusion, 3-state resource/effort (recommended/selectable/used), inherited vs deliberate.
- B6: Consuntivo vs Preventivo per lot, full-rework delegation recognition even on passing final output,
      duration-only telemetry != economic measurement, verified tariff requirement for monetary_cost.
- B7: Portability without Vault, CLI config, subagents, or telemetry; standalone validate-event & --allow-degraded.
- B8: Cross-project lesson retrieval, exclusion of SUPERSEDED/OBSOLETE/STALE/REVOKED & retracted lessons,
      flagging invalid citations in prior_lessons_consulted, R1 trust boundaries preserved.
- B9: Mid-run re-evaluation preserving original first_recommended and detecting retroactive same-plan_id rewrites.
- B10: Missed opportunities (all 4 evidence modes) with quality-adequacy and net-convenience gates.
- Compatibility with legacy 0.7.1 / early 0.8.0 events, 0.13->0.14 cache rebuild, and SQLite/RO/compact/rebuild parity.
"""
from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

from awa_vault import (  # noqa: E402
    AWAConfig,
    AWAVault,
    CACHE_VERSION,
    ReadOnlyVaultReader,
    SCHEMA_VERSION,
    VERSION,
    reconcile_run_plan_and_execution,
    validate_event,
)

CLI = [sys.executable, "-B", str(SCRIPTS / "awa_cli.py")]
TS0 = "2026-12-14T10:00:00Z"
TS1 = "2026-12-14T10:05:00Z"
TS2 = "2026-12-14T10:10:00Z"
TS3 = "2026-12-14T10:15:00Z"


def record(results: List[Dict[str, Any]], cid: str, ok: bool, detail: str = "") -> None:
    results.append({"id": cid, "ok": bool(ok), "detail": detail})


def _ev(eid: str, etype: str, rid: str | None, payload: Dict[str, Any], *, occurred_at: str = TS0, arch: str = VERSION) -> Dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "event_id": eid,
        "occurred_at": occurred_at,
        "event_type": etype,
        "architect_version": arch,
        "environment": "antigravity-cli",
        "device_id": "SYNTH-PC",
        "run_id": rid,
        "project_id": "SYNTH_BLOCK_B",
        "task_family": "block_b_test",
        "summary": f"SYNTH: {etype}",
        "payload": payload,
    }


def _spec(rec: str, sel: str, sm: str = "deliberate", basis: str = "verified_in_session") -> Dict[str, Any]:
    return {"recommended": rec, "selectable": sel, "selection_mode": sm, "capability_basis": basis}


def _exec_spec(used: str, sm: str = "deliberate", obs: str = "MEASURED") -> Dict[str, Any]:
    return {"used": used, "selection_mode": sm, "observability": obs}


def _sim_acc_verifier(ctx: Dict[str, Any]) -> bool:
    return (ctx.get("acceptance") or {}).get("attested_by") == "block_b_sim_channel"


def _sim_ver_verifier(ctx: Dict[str, Any]) -> bool:
    return (ctx.get("technical_verification") or {}).get("verifier_id") == "block_b_det_verifier"


def _run_cli(args: List[str], *, env: Dict[str, str], check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(CLI + args, env=env, capture_output=True, text=True, check=check)


def run_all_checks() -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    rid = "R_01JZZZZ00000000000000B0000"

    # -------------------------------------------------------------------------
    # 1. Valid vs incomplete/incoherent comparative budgets (B1-B5, B7)
    # -------------------------------------------------------------------------
    valid_rec = {
        "plan_id": "P_B01",
        "reconciliation_level": "STEP_RECONCILED",
        "budget_timing": {"recording_mode": "pre_execution", "decided_at": TS0, "before_onerous_work": True},
        "planned_steps": [
            {
                "step_id": "S01_BATCH_CLASSIFY",
                "planned_units": {"logical_units": 78, "batches": 1},
                "strategy_budget": {
                    "lot_id": "LOT_MECH",
                    "direct_estimate": "medium",
                    "best_alternative": {"strategy": "DETERMINISTIC", "estimate": "very_low", "selectable": True, "adequate_quality": True},
                    "verification_integration_estimate": "very_low",
                    "alternatives_evaluated": True,
                    "key_uncertainties": "Edge syntax variations in 5 tickets",
                    "decision": {
                        "strategy": "DETERMINISTIC",
                        "resource": _spec("tool", "tool"),
                        "effort": _spec("reduced", "inherited", "inherited"),
                        "aggregation": "batched",
                        "verification": "automatic",
                    },
                    "rationale": "Exact rule taxonomy lets local Python script classify 78 tickets at near-zero cost.",
                },
            },
            {
                "step_id": "S02_EXCEPTIONS_DIRECT",
                "planned_units": {"logical_units": 12, "batches": 1},
                "strategy_budget": {
                    "lot_id": "LOT_EXC",
                    "direct_estimate": "low",
                    "best_alternative": {"strategy": "DELEGATE", "estimate": "medium", "selectable": True, "adequate_quality": True},
                    "verification_integration_estimate": "low",
                    "alternatives_evaluated": True,
                    "decision": {
                        "strategy": "DIRECT",
                        "resource": _spec("current_model", "current_model"),
                        "effort": _spec("ordinary", "ordinary"),
                        "aggregation": "exceptions",
                        "verification": "full",
                    },
                    "rationale": "12 ambiguous exceptions fit one direct pass without coordination overhead.",
                },
            },
        ],
    }
    record(results, "B01_VALID_BUDGET", validate_event(_ev("01JZZZZ00000000000000B0001", "run.recommended", rid, valid_rec)) == [], "valid 5D budget")

    # Incomplete budget (missing 5D verification) rejected
    bad_incomplete = json.loads(json.dumps(valid_rec))
    del bad_incomplete["planned_steps"][0]["strategy_budget"]["decision"]["verification"]
    errs_inc = validate_event(_ev("01JZZZZ00000000000000B0002", "run.recommended", rid, bad_incomplete))
    record(results, "B02_INCOMPLETE_BUDGET_REJECTED", any("verification" in e for e in errs_inc), str(errs_inc))

    # Incoherent strategy/resource checks (B4, B5, B7)
    bad_det = json.loads(json.dumps(valid_rec))
    bad_det["planned_steps"][0]["strategy_budget"]["decision"]["resource"] = _spec("economy_model", "economy_model")
    errs_det = validate_event(_ev("01JZZZZ00000000000000B0003", "run.recommended", rid, bad_det))
    record(results, "B03_DETERMINISTIC_NEEDS_TOOL", any("DETERMINISTIC" in e for e in errs_det), str(errs_det))

    bad_dir_tool = json.loads(json.dumps(valid_rec))
    bad_dir_tool["planned_steps"][1]["strategy_budget"]["decision"]["resource"] = _spec("tool", "tool")
    errs_dir = validate_event(_ev("01JZZZZ00000000000000B0004", "run.recommended", rid, bad_dir_tool))
    record(results, "B04_DIRECT_CANNOT_USE_TOOL", any("DIRECT" in e for e in errs_dir), str(errs_dir))

    bad_del_unavail = json.loads(json.dumps(valid_rec))
    bad_del_unavail["planned_steps"][1]["strategy_budget"]["decision"]["strategy"] = "DELEGATE"
    bad_del_unavail["planned_steps"][1]["strategy_budget"]["decision"]["resource"] = _spec("economy_model", "unavailable", "unavailable", "unavailable")
    errs_del_u = validate_event(_ev("01JZZZZ00000000000000B0005", "run.recommended", rid, bad_del_unavail))
    record(results, "B05_DELEGATE_UNAVAILABLE_REJECTED", any("unavailable" in e.lower() for e in errs_del_u), str(errs_del_u))

    bad_del_ver_eq = json.loads(json.dumps(valid_rec))
    bad_del_ver_eq["planned_steps"][1]["strategy_budget"]["decision"]["strategy"] = "DELEGATE"
    bad_del_ver_eq["planned_steps"][1]["strategy_budget"]["decision"]["resource"] = _spec("economy_model", "economy_model")
    bad_del_ver_eq["planned_steps"][1]["strategy_budget"]["verification_equals_execution"] = True
    errs_b4 = validate_event(_ev("01JZZZZ00000000000000B0006", "run.recommended", rid, bad_del_ver_eq))
    record(results, "B06_B4_VERIFICATION_EQUALS_EXEC_REJECTED", any("verification_equals_execution" in e for e in errs_b4), str(errs_b4))

    bad_effort_inh = json.loads(json.dumps(valid_rec))
    bad_effort_inh["planned_steps"][1]["strategy_budget"]["decision"]["effort"] = _spec("ordinary", "inherited", "deliberate")
    errs_inh = validate_event(_ev("01JZZZZ00000000000000B0007", "run.recommended", rid, bad_effort_inh))
    record(results, "B07_INHERITED_NOT_DELIBERATE", any("deliberate" in e for e in errs_inh), str(errs_inh))

    bad_blocked = json.loads(json.dumps(valid_rec))
    bad_blocked["planned_steps"][1]["strategy_budget"]["decision"]["strategy"] = "BLOCKED"
    errs_blk = validate_event(_ev("01JZZZZ00000000000000B0008", "run.recommended", rid, bad_blocked))
    record(results, "B08_BLOCKED_REQUIRES_REAL_BLOCKER", any("BLOCKED" in e for e in errs_blk), str(errs_blk))

    # DIRECT without evaluating alternatives is explicitly flagged in reconciliation (B1)
    rec_uneval = {
        "plan_id": "P_UNEVAL",
        "reconciliation_level": "STEP_RECONCILED",
        "planned_steps": [{
            "step_id": "S_DIR_ONLY",
            "planned_units": {"logical_units": 5},
            "strategy_budget": {
                "direct_estimate": "low",
                "verification_integration_estimate": "low",
                "alternatives_evaluated": False,
                "decision": {
                    "strategy": "DIRECT",
                    "resource": _spec("current_model", "current_model"),
                    "effort": _spec("ordinary", "inherited", "inherited"),
                    "aggregation": "single",
                    "verification": "full",
                },
                "rationale": "Executed directly without checking alternatives.",
            },
        }],
    }
    exe_uneval = {
        "reconciles_plan_id": "P_UNEVAL",
        "reconciliation_level": "STEP_RECONCILED",
        "executed_units": [{
            "exec_id": "E_DIR", "linked_step_ids": ["S_DIR_ONLY"], "relation_to_plan": "1:1",
            "actual_units": {"logical_units": 5, "batches_executed": 1, "delivered_units": 5},
            "strategy_outcome": {
                "actual_strategy": "DIRECT", "result_usability": "usable", "repeat_choice": "with_changes",
                "resource": _exec_spec("current_model", "inherited", "INFERRED"),
            },
        }],
        "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "5/5", "execution_status": "COMPLETED"},
    }
    rec_mot = reconcile_run_plan_and_execution(valid_rec, {
        "reconciles_plan_id": "P_B01", "reconciliation_level": "STEP_RECONCILED",
        "executed_units": [
            {"exec_id": "E1", "linked_step_ids": ["S01_BATCH_CLASSIFY"], "relation_to_plan": "1:1",
             "actual_units": {"logical_units": 78, "batches_executed": 1, "delivered_units": 78},
             "strategy_outcome": {"actual_strategy": "DETERMINISTIC", "result_usability": "usable", "repeat_choice": "yes", "resource": _exec_spec("tool")}},
            {"exec_id": "E2", "linked_step_ids": ["S02_EXCEPTIONS_DIRECT"], "relation_to_plan": "1:1",
             "actual_units": {"logical_units": 12, "batches_executed": 1, "delivered_units": 12},
             "strategy_outcome": {"actual_strategy": "DIRECT", "result_usability": "usable", "repeat_choice": "yes", "resource": _exec_spec("current_model")}},
        ],
        "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "90/90", "execution_status": "COMPLETED"},
    })
    rec_un = reconcile_run_plan_and_execution(rec_uneval, exe_uneval)
    record(
        results, "B09_DIRECT_MOTIVATED_VS_UNEVALUATED",
        rec_mot["strategy_reconciliation"]["summary"]["direct_motivated_count"] == 1
        and rec_un["strategy_reconciliation"]["summary"]["direct_unevaluated_count"] == 1
        and rec_un["strategy_reconciliation"]["lot_reconciliation"][0]["direct_classification"] == "DIRECT_ALTERNATIVES_NOT_EVALUATED",
        f"mot={rec_mot['strategy_reconciliation']['summary']} uneval={rec_un['strategy_reconciliation']['summary']}",
    )

    # -------------------------------------------------------------------------
    # 2. Budget timing: pre_execution vs deferred_recording vs retrospective (B3)
    # -------------------------------------------------------------------------
    bad_def = {"plan_id": "P_DEF", "budget_timing": {"recording_mode": "deferred_recording"}}
    errs_def = validate_event(_ev("01JZZZZ00000000000000B0009", "run.recommended", rid, bad_def))
    record(results, "B10_DEFERRED_NEEDS_DECIDED_AT_AND_REASON", any("decided_at" in e for e in errs_def) and any("reason_if_deferred" in e for e in errs_def), str(errs_def))

    # -------------------------------------------------------------------------
    # 3. Full rework delegation visibility even when final output succeeds (B6)
    # -------------------------------------------------------------------------
    rec_del = {
        "plan_id": "P_DEL_RW", "reconciliation_level": "STEP_RECONCILED",
        "budget_timing": {"recording_mode": "pre_execution", "decided_at": TS0, "before_onerous_work": True},
        "planned_steps": [{
            "step_id": "S_LOT", "planned_units": {"logical_units": 40, "batches": 2},
            "strategy_budget": {
                "direct_estimate": "high",
                "best_alternative": {"strategy": "DELEGATE", "estimate": "low", "selectable": True, "adequate_quality": True},
                "verification_integration_estimate": "low",
                "alternatives_evaluated": True,
                "decision": {
                    "strategy": "DELEGATE", "resource": _spec("economy_model", "economy_model"),
                    "effort": _spec("reduced", "reduced"), "aggregation": "batched", "verification": "sampled",
                },
                "rationale": "Delegate 40 homogeneous checks in 2 batches.",
            },
        }],
    }
    exe_del_reworked = {
        "reconciles_plan_id": "P_DEL_RW", "reconciliation_level": "STEP_RECONCILED",
        "executed_units": [
            {
                "exec_id": "E1_DELEGATE_FAILED", "linked_step_ids": ["S_LOT"], "relation_to_plan": "1:1",
                "superseded": True,
                "actual_units": {"logical_units": 20, "batches_executed": 1, "delivered_units": 0},
                "strategy_outcome": {
                    "actual_strategy": "DELEGATE", "result_usability": "unusable", "repeat_choice": "no",
                    "rework_performed": True, "rework_scope": "full",
                    "resource": _exec_spec("economy_model", "deliberate", "MEASURED"),
                },
            },
            {
                "exec_id": "E2_RETURN_DIRECT", "linked_step_ids": ["S_LOT"], "relation_to_plan": "REPLACED",
                "actual_units": {"logical_units": 40, "batches_executed": 1, "delivered_units": 40},
                "strategy_outcome": {
                    "actual_strategy": "DIRECT", "result_usability": "usable", "repeat_choice": "with_changes",
                    "integration_cost": "high", "rework_performed": True, "rework_scope": "full",
                    "returned_to_direct": True,
                    "resource": _exec_spec("current_model", "deliberate", "MEASURED"),
                },
            },
        ],
        "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "40/40", "execution_status": "COMPLETED"},
    }
    recon_rw = reconcile_run_plan_and_execution(rec_del, exe_del_reworked)
    sr_rw = recon_rw["strategy_reconciliation"]
    record(
        results, "B11_FULL_REWORK_DELEGATION_VISIBLE",
        recon_rw["status"] == "VERIFIED"
        and sr_rw["summary"]["full_rework_delegations_count"] == 1
        and sr_rw["summary"]["returned_to_direct_count"] == 1
        and sr_rw["lot_reconciliation"][0]["full_rework_delegation"] is True
        and sr_rw["lot_reconciliation"][0]["result_usability"] == "usable",
        str(sr_rw),
    )

    # Unusable result cannot claim repeat_choice='yes'
    bad_unusable = {
        "reconciles_plan_id": "P_DEL_RW", "reconciliation_level": "STEP_RECONCILED",
        "executed_units": [{
            "exec_id": "E_BAD", "linked_step_ids": ["S_LOT"], "relation_to_plan": "1:1",
            "strategy_outcome": {"actual_strategy": "DELEGATE", "result_usability": "unusable", "repeat_choice": "yes"},
        }],
    }
    errs_un = validate_event(_ev("01JZZZZ00000000000000B0010", "run.execution", rid, bad_unusable))
    record(results, "B12_UNUSABLE_CANNOT_REPEAT_YES", any("repeat_choice" in e for e in errs_un), str(errs_un))

    # -------------------------------------------------------------------------
    # 4. Telemetry qualification: duration-only != economic; monetary requires tariff (B6)
    # -------------------------------------------------------------------------
    exe_dur_only = {
        "reconciles_plan_id": "P_DEL_RW", "reconciliation_level": "STEP_RECONCILED",
        "executed_units": [{
            "exec_id": "E_DUR", "linked_step_ids": ["S_LOT"], "relation_to_plan": "1:1",
            "actual_units": {"logical_units": 40, "batches_executed": 1, "delivered_units": 40},
            "strategy_outcome": {"actual_strategy": "DIRECT", "result_usability": "usable", "repeat_choice": "yes"},
        }],
        "telemetry_raw": {"measurement_status": "MEASURED", "elapsed_wall_s": 14.2, "active_human_s": 3.0},
        "economic_comparison": {"savings_claim_status": "ESTIMATED", "has_direct_measured_baseline": False},
        "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "40/40", "execution_status": "COMPLETED"},
    }
    r_dur = reconcile_run_plan_and_execution(rec_del, exe_dur_only)
    record(
        results, "B13_DURATION_ONLY_NOT_ECONOMIC",
        r_dur["telemetry_verification"] == "PARTIAL"
        and "duration_only_not_economic_measurement" in r_dur["verification_limits"]
        and r_dur["strategy_reconciliation"]["economic_telemetry_status"] == "DURATION_ONLY_NOT_ECONOMIC",
        str(r_dur),
    )

    exe_bad_savings = dict(exe_dur_only, economic_comparison={"savings_claim_status": "MEASURED", "has_direct_measured_baseline": False})
    errs_sav = validate_event(_ev("01JZZZZ00000000000000B0011", "run.execution", rid, exe_bad_savings))
    r_sav = reconcile_run_plan_and_execution(rec_del, {
        **exe_dur_only,
        "economic_comparison": {"savings_claim_status": "MEASURED", "has_direct_measured_baseline": True},
    })
    record(
        results, "B14_MEASURED_SAVINGS_WITHOUT_BASELINE_OR_TOKENS_REJECTED",
        any("has_direct_measured_baseline" in e for e in errs_sav)
        and not r_sav["valid"] and r_sav["status"] == "INCONSISTENT",
        f"errs={errs_sav} r_sav={r_sav['errors']}",
    )

    exe_bad_money = dict(exe_dur_only, telemetry_raw={"measurement_status": "MEASURED", "input_tokens": 1000, "monetary_cost": 0.25})
    errs_mon = validate_event(_ev("01JZZZZ00000000000000B0012", "run.execution", rid, exe_bad_money))
    record(results, "B15_MONETARY_COST_REQUIRES_VERIFIED_TARIFF", any("tariff_verified" in e for e in errs_mon), str(errs_mon))

    # -------------------------------------------------------------------------
    # 5. Missed opportunities: 4 situations + negative quality/selectability gates (B10)
    # -------------------------------------------------------------------------
    rec_mo = json.loads(json.dumps(rec_del))
    rec_mo["planned_steps"].extend([
        {
            "step_id": "S_HYP", "planned_units": {"logical_units": 10, "batches": 1},
            "strategy_budget": {**rec_del["planned_steps"][0]["strategy_budget"], "decision": {**rec_del["planned_steps"][0]["strategy_budget"]["decision"], "strategy": "DIRECT", "resource": _spec("current_model", "current_model")}},
        },
        {
            "step_id": "S_INS", "planned_units": {"logical_units": 10, "batches": 1},
            "strategy_budget": {**rec_del["planned_steps"][0]["strategy_budget"], "decision": {**rec_del["planned_steps"][0]["strategy_budget"]["decision"], "strategy": "DIRECT", "resource": _spec("current_model", "current_model")}},
        },
    ])
    exe_missed_ok = {
        "reconciles_plan_id": "P_DEL_RW", "reconciliation_level": "STEP_RECONCILED",
        "executed_units": [
            {
                "exec_id": "E_MO", "linked_step_ids": ["S_LOT"], "relation_to_plan": "1:1",
                "actual_units": {"logical_units": 40, "batches_executed": 1, "delivered_units": 40},
                "strategy_outcome": {"actual_strategy": "DIRECT", "result_usability": "usable", "repeat_choice": "yes"},
            },
            {
                "exec_id": "E_MO_HYP", "linked_step_ids": ["S_HYP"], "relation_to_plan": "1:1",
                "actual_units": {"logical_units": 10, "batches_executed": 1, "delivered_units": 10},
                "strategy_outcome": {"actual_strategy": "DIRECT", "result_usability": "usable", "repeat_choice": "yes"},
            },
            {
                "exec_id": "E_MO_INS", "linked_step_ids": ["S_INS"], "relation_to_plan": "1:1",
                "actual_units": {"logical_units": 10, "batches_executed": 1, "delivered_units": 10},
                "strategy_outcome": {"actual_strategy": "DIRECT", "result_usability": "usable", "repeat_choice": "yes"},
            },
        ],
        "missed_opportunities": [
            {
                "step_id": "S_LOT", "chosen_strategy": "DIRECT", "alternative_strategy": "DELEGATE",
                "alternative_resource": "economy_model", "alternative_selectable": True,
                "alternative_adequate_quality": True, "net_convenient_after_overhead": True,
                "evidence_mode": "known_test_alternative", "status": "RECORDED",
            },
            {
                "step_id": "S_HYP", "chosen_strategy": "DIRECT", "alternative_strategy": "DELEGATE",
                "alternative_resource": "economy_model", "alternative_selectable": True,
                "alternative_adequate_quality": True, "net_convenient_after_overhead": False,
                "evidence_mode": "hypothetical_only", "status": "HYPOTHESIS",
            },
            {
                "step_id": "S_INS", "chosen_strategy": "DIRECT", "alternative_strategy": "DETERMINISTIC",
                "alternative_selectable": False, "alternative_adequate_quality": False,
                "net_convenient_after_overhead": False, "evidence_mode": "insufficient_information",
                "status": "NOT_EVALUATED",
            },
        ],
        "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "60/60", "execution_status": "COMPLETED"},
    }
    errs_mo_ok = validate_event(_ev("01JZZZZ00000000000000B0013", "run.execution", rid, exe_missed_ok))
    r_mo = reconcile_run_plan_and_execution(rec_mo, exe_missed_ok)["strategy_reconciliation"]["summary"]
    record(
        results, "B16_MISSED_OPPORTUNITIES_FOUR_REGIMES",
        errs_mo_ok == []
        and r_mo["missed_opportunities_counted"] == 1
        and r_mo["hypothetical_opportunities_count"] == 1
        and r_mo["insufficient_info_opportunities_count"] == 1,
        f"errs={errs_mo_ok} sum={r_mo}",
    )

    bad_mo_qual = json.loads(json.dumps(exe_missed_ok))
    bad_mo_qual["missed_opportunities"][0]["alternative_adequate_quality"] = False
    errs_mo_bad = validate_event(_ev("01JZZZZ00000000000000B0014", "run.execution", rid, bad_mo_qual))
    bad_mo_hyp = json.loads(json.dumps(exe_missed_ok))
    bad_mo_hyp["missed_opportunities"][1]["status"] = "RECORDED"
    errs_mo_hyp = validate_event(_ev("01JZZZZ00000000000000B0015", "run.execution", rid, bad_mo_hyp))
    bad_mo_ins = json.loads(json.dumps(exe_missed_ok))
    bad_mo_ins["missed_opportunities"][2]["estimated_savings"] = 100
    errs_mo_ins = validate_event(_ev("01JZZZZ00000000000000B0016", "run.execution", rid, bad_mo_ins))
    record(
        results, "B17_MISSED_OPPORTUNITY_GATES_ENFORCED",
        any("adequate_quality" in e for e in errs_mo_bad)
        and any("hypothetical_only" in e for e in errs_mo_hyp)
        and any("insufficient_information" in e for e in errs_mo_ins),
        f"qual={errs_mo_bad} hyp={errs_mo_hyp} ins={errs_mo_ins}",
    )

    # -------------------------------------------------------------------------
    # 6. End-to-end Vault tests: B3 deferred/retrospective, B8 superseded exclusion,
    #    B9 mid-run reroute & anti-rewrite, B7 no-Vault/CLI degradation, parity, 0.13->0.14 rebuild
    # -------------------------------------------------------------------------
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        cfg = AWAConfig(
            mode="LOCAL", vault_root=str(base / "vault"), device_id="SYNTH-PC",
            environment_id="antigravity-cli", config_path=base / "cfg.json",
            cache_db=str(base / "cache.db"), isolated_root=str(base),
        )
        cfg.save()
        v = AWAVault(cfg, acceptance_verifier=_sim_acc_verifier, verification_verifier=_sim_ver_verifier)
        try:
            # B8: Populate cross-project valid, SUPERSEDED, and retracted lessons
            ev_valid = v.observe_pattern(
                pattern_id="lot_verification_before_scale", version="1.0", task_family="research_audit",
                outcome="FIRST_PASS_ACCEPTED",
                acceptance={"provenance": "dedicated_human_mechanism", "attested_by": "block_b_sim_channel",
                            "confirmed_after_delivery": True, "pertinent_to_result": True},
                technical_verification={"status": "PASSED", "method": "deterministic", "subject": "sample_gate", "evidence": "caught lot-1 bias"},
                applies_when="multi-lot verification or research synthesis across projects",
                notes="applies_when: multi-lot work; scope: environment; observed: bad worker fails lot 1; solution: verify lot 1 before scaling; avoid: running all lots blind; evidence: sample_gate",
            )
            ev_sup = v.observe_pattern(
                pattern_id="legacy_manual_csv_split", version="1.0", task_family="research_audit",
                outcome="SUPERSEDED",
                applies_when="splitting multi-lot research tables",
                notes="applies_when: research tables; scope: environment; observed: old manual workflow; solution: manual split; avoid: stale; evidence: superseded by deterministic script",
                metrics={"superseded": True, "superseded_by": "lot_verification_before_scale"},
            )
            ev_ret = v.observe_pattern(
                pattern_id="retracted_blind_batch", version="1.0", task_family="research_audit",
                outcome="FIRST_PASS_ACCEPTED",
                acceptance={"provenance": "dedicated_human_mechanism", "attested_by": "block_b_sim_channel",
                            "confirmed_after_delivery": True, "pertinent_to_result": True},
                applies_when="multi-lot batching",
                notes="applies_when: batching; scope: environment; observed: bad test; solution: blind batch; evidence: retracted",
            )
            v.retract(ev_ret["event_id"], reason="Superseded bad test data")

            qc_active = v.query_context(task_family="other_project", query="multi-lot")
            active_pids = [x.get("pattern_id") for x in qc_active["environment_lessons"]]
            excl_pids = [x.get("pattern_id") for x in qc_active["excluded_superseded_lessons"]]
            qc_incl = v.query_context(task_family="other_project", query="multi-lot", include_superseded=True)
            incl_pids = [x.get("pattern_id") for x in qc_incl["environment_lessons"]]
            record(
                results, "B18_SUPERSEDED_AND_RETRACTED_EXCLUDED",
                "lot_verification_before_scale" in active_pids
                and "legacy_manual_csv_split" not in active_pids
                and "retracted_blind_batch" not in active_pids
                and "legacy_manual_csv_split" in excl_pids
                and "legacy_manual_csv_split" in incl_pids,
                f"active={active_pids} excl={excl_pids} incl={incl_pids}",
            )

            # B9: Mid-run reroute preserves original first_recommended and tracks lot deviation
            r_b9 = v.start_run(project_id="PROJ_B9", task_family="research_audit", description="Lot-1 defect reroute")["run_id"]
            rec_b9 = {
                "plan_id": "P_B9_ORIG", "reconciliation_level": "STEP_RECONCILED",
                "budget_timing": {"recording_mode": "pre_execution", "decided_at": TS0, "before_onerous_work": True},
                "prior_lessons_consulted": [
                    {"lesson_id": "lot_verification_before_scale", "source_event_id": ev_valid["event_id"], "effect": "confirmed_decision", "affected_step_ids": ["S_LOTS"]},
                    {"lesson_id": "legacy_manual_csv_split", "source_event_id": ev_sup["event_id"], "effect": "excluded_superseded"},
                ],
                "planned_steps": [{
                    "step_id": "S_LOTS", "planned_units": {"logical_units": 120, "batches": 6},
                    "strategy_budget": {
                        "direct_estimate": "high",
                        "best_alternative": {"strategy": "DELEGATE", "estimate": "low", "selectable": True, "adequate_quality": True},
                        "verification_integration_estimate": "low",
                        "alternatives_evaluated": True,
                        "decision": {
                            "strategy": "DELEGATE", "resource": _spec("economy_model", "economy_model"),
                            "effort": _spec("reduced", "reduced"), "aggregation": "batched", "verification": "sampled",
                        },
                        "rationale": "Delegate 6 lots of 20 with lot-1 sample gate.",
                    },
                }],
            }
            v.write_event("run.recommended", run_id=r_b9, occurred_at=TS0, summary="initial budget", payload=rec_b9)
            v.write_event("run.rerouted", run_id=r_b9, occurred_at=TS1, summary="lot-1 systematic defect", payload={
                "previous_plan_id": "P_B9_ORIG", "new_plan_id": "P_B9_V2",
                "previous_strategy": "DELEGATE", "new_strategy": "DIRECT",
                "trigger_signal": {"type": "systematic_defect_sample_1", "defect_rate": 0.65},
                "reroute_reason": "Lot 1 showed 13/20 malformed rows; stop remaining delegated lots and switch to DIRECT+script.",
                "affected_step_ids": ["S_LOTS"],
            })
            v.write_event("run.execution", run_id=r_b9, occurred_at=TS2, summary="lot1+direct", payload={
                "reconciles_plan_id": "P_B9_V2", "reconciliation_level": "STEP_RECONCILED",
                "delivery_status": "DELIVERED",
                "executed_units": [
                    {
                        "exec_id": "E_LOT1_FAIL", "linked_step_ids": ["S_LOTS"], "relation_to_plan": "1:N_split",
                        "actual_units": {"logical_units": 20, "batches_executed": 1, "delivered_units": 0},
                        "strategy_outcome": {
                            "actual_strategy": "DELEGATE", "result_usability": "unusable", "repeat_choice": "no",
                            "rework_performed": True, "rework_scope": "full", "resource": _exec_spec("economy_model"),
                        },
                    },
                    {
                        "exec_id": "E_REMAIN_DIRECT", "linked_step_ids": ["S_LOTS"], "relation_to_plan": "REPLACED",
                        "actual_units": {"logical_units": 120, "batches_executed": 1, "delivered_units": 120},
                        "strategy_outcome": {
                            "actual_strategy": "DIRECT", "result_usability": "usable", "repeat_choice": "with_changes",
                            "integration_cost": "medium", "rework_performed": True, "rework_scope": "full",
                            "returned_to_direct": True, "resource": _exec_spec("current_model"),
                        },
                    },
                ],
                "telemetry_raw": {
                    "scope": "coordinator_plus_branches_deduplicated", "convention": "codex_cached_included_in_input",
                    "measurement_status": "MEASURED", "input_tokens": 18000, "output_tokens": 2200, "elapsed_wall_s": 42.0,
                },
                "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "120/120", "execution_status": "COMPLETED"},
                "technical_verification": {"status": "PASSED", "method": "deterministic", "verifier_id": "block_b_det_verifier", "evidence": "all 120 rows validated"},
            })
            v.close_run(r_b9, outcome="MINOR_CORRECTION", acceptance={"provenance": "dedicated_human_mechanism", "attested_by": "block_b_sim_channel", "confirmed_after_delivery": True, "pertinent_to_result": True})
            recon_b9 = v.get_run_reconciliation(r_b9)
            sr_b9 = recon_b9["strategy_reconciliation"]
            record(
                results, "B19_MIDRUN_REROUTE_AND_ORIGINAL_PRESERVED",
                recon_b9["status"] == "VERIFIED"
                and recon_b9["plan_chain"] == ["P_B9_ORIG", "P_B9_V2"]
                and sr_b9["original_budget_preserved"] is True
                and sr_b9["budget_timeliness"] == "PRE_EXECUTION"
                and sr_b9["probative_pre_execution"] is True
                and sr_b9["summary"]["reroutes_count"] == 1
                and sr_b9["summary"]["full_rework_delegations_count"] == 1
                and sr_b9["summary"]["prior_lessons_applied_count"] == 1
                and sr_b9["summary"]["prior_lessons_excluded_count"] == 1,
                str(sr_b9),
            )

            # B9 negative: retroactive rewrite of same plan_id in second run.recommended flagged
            r_rew = v.start_run(project_id="PROJ_REW", task_family="research_audit", description="Retroactive rewrite")["run_id"]
            v.write_event("run.recommended", run_id=r_rew, occurred_at=TS0, summary="orig", payload={
                "plan_id": "P_SAME", "reconciliation_level": "STEP_RECONCILED",
                "planned_steps": [{"step_id": "S1", "planned_units": {"logical_units": 10}, "strategy_budget": valid_rec["planned_steps"][0]["strategy_budget"]}],
            })
            v.write_event("run.recommended", run_id=r_rew, occurred_at=TS2, summary="rewrite", payload={
                "plan_id": "P_SAME", "reconciliation_level": "STEP_RECONCILED",
                "planned_steps": [{"step_id": "S1", "planned_units": {"logical_units": 10}, "strategy_budget": valid_rec["planned_steps"][1]["strategy_budget"]}],
            })
            v.write_event("run.execution", run_id=r_rew, occurred_at=TS1, summary="exec", payload={
                "reconciles_plan_id": "P_SAME", "reconciliation_level": "STEP_RECONCILED",
                "executed_units": [{"exec_id": "E1", "linked_step_ids": ["S1"], "relation_to_plan": "1:1", "actual_units": {"logical_units": 10, "batches_executed": 1, "delivered_units": 10}}],
                "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "10/10", "execution_status": "COMPLETED"},
            })
            recon_rew = v.get_run_reconciliation(r_rew)
            record(
                results, "B20_RETROACTIVE_BUDGET_REWRITE_AND_TIMING_CAUGHT",
                recon_rew["status"] == "INCONSISTENT"
                and recon_rew["strategy_reconciliation"]["original_budget_preserved"] is False
                and "retroactive_budget_rewrite_detected" in recon_rew["errors"],
                str(recon_rew),
            )

            # B3 negative: run.recommended written AFTER run.execution without deferred_recording -> RETROSPECTIVE
            r_post = v.start_run(project_id="PROJ_POST", task_family="research_audit", description="Post-exec budget")["run_id"]
            v.write_event("run.execution", run_id=r_post, occurred_at=TS0, summary="exec first", payload={
                "reconciles_plan_id": "P_POST", "reconciliation_level": "STEP_RECONCILED",
                "executed_units": [{"exec_id": "E1", "linked_step_ids": ["S1"], "relation_to_plan": "1:1", "actual_units": {"logical_units": 10, "batches_executed": 1, "delivered_units": 10}}],
                "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "10/10", "execution_status": "COMPLETED"},
            })
            v.write_event("run.recommended", run_id=r_post, occurred_at=TS1, summary="budget late", payload={
                "plan_id": "P_POST", "reconciliation_level": "STEP_RECONCILED",
                "planned_steps": [{"step_id": "S1", "planned_units": {"logical_units": 10}, "strategy_budget": valid_rec["planned_steps"][1]["strategy_budget"]}],
            })
            recon_post = v.get_run_reconciliation(r_post)
            record(
                results, "B21_POST_EXECUTION_BUDGET_MARKED_RETROSPECTIVE",
                recon_post["strategy_reconciliation"]["budget_timeliness"] == "RETROSPECTIVE"
                and recon_post["strategy_reconciliation"]["probative_pre_execution"] is False
                and "budget_recorded_after_execution" in recon_post["verification_limits"],
                str(recon_post),
            )

            # B8 negative: citing superseded or retracted lesson as active effect fails reconciliation
            r_bad_l = v.start_run(project_id="PROJ_BADL", task_family="research_audit", description="Cite superseded")["run_id"]
            v.write_event("run.recommended", run_id=r_bad_l, occurred_at=TS0, summary="bad cite", payload={
                "plan_id": "P_BADL", "reconciliation_level": "STEP_RECONCILED",
                "prior_lessons_consulted": [{"lesson_id": "legacy_manual_csv_split", "source_event_id": ev_sup["event_id"], "effect": "modified_decision"}],
                "planned_steps": [{"step_id": "S1", "planned_units": {"logical_units": 5}, "strategy_budget": valid_rec["planned_steps"][1]["strategy_budget"]}],
            })
            v.write_event("run.execution", run_id=r_bad_l, occurred_at=TS1, summary="exec", payload={
                "reconciles_plan_id": "P_BADL", "reconciliation_level": "STEP_RECONCILED",
                "executed_units": [{"exec_id": "E1", "linked_step_ids": ["S1"], "relation_to_plan": "1:1", "actual_units": {"logical_units": 5, "batches_executed": 1, "delivered_units": 5}}],
                "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "5/5", "execution_status": "COMPLETED"},
            })
            recon_bl = v.get_run_reconciliation(r_bad_l)
            record(
                results, "B22_CITING_SUPERSEDED_LESSON_FLAGGED",
                recon_bl["status"] == "INCONSISTENT"
                and "cited_superseded_or_retracted_lesson" in recon_bl["errors"]
                and ev_sup["event_id"] in recon_bl["strategy_reconciliation"]["summary"]["cited_invalid_lessons"],
                str(recon_bl),
            )

            # Historical 0.7.1 event compatibility (no Block B fields, no retroactive errors)
            r_hist = v.start_run(project_id="PROJ_HIST", task_family="legacy_tf", description="Legacy 0.7.1")["run_id"]
            v.write_event("run.recommended", run_id=r_hist, occurred_at=TS0, architect_version="0.7.1", summary="0.7.1 rec", payload={"tier": "BALANCED"})
            v.write_event("run.execution", run_id=r_hist, occurred_at=TS1, architect_version="0.7.1", summary="0.7.1 exe", payload={"actual_resource": "legacy-model"})
            v.close_run(r_hist, outcome="FIRST_PASS_ACCEPTED")
            recon_hist = v.get_run_reconciliation(r_hist)
            record(
                results, "B23_LEGACY_COMPATIBILITY_NO_RETROACTIVE_ERRORS",
                recon_hist["status"] == "HISTORICAL_UNVERIFIED"
                and "strategy_reconciliation" not in recon_hist
                and recon_hist["errors"] == [],
                str(recon_hist),
            )

            # Parity across SQLite, compact(), rebuild_cache(), and ReadOnlyVaultReader
            v.compact()
            q_sql = v.query_context(task_family="research_audit", query="multi-lot", limit=20)
            v.rebuild_cache()
            q_reb = v.query_context(task_family="research_audit", query="multi-lot", limit=20)
            ro = ReadOnlyVaultReader(
                vault_root=base / "vault", device_id="SYNTH-PC", environment_id="antigravity-cli",
                acceptance_verifier=_sim_acc_verifier, verification_verifier=_sim_ver_verifier,
            )
            q_ro = ro.query_context(task_family="research_audit", query="multi-lot", limit=20)
            ro_idx = ReadOnlyVaultReader(
                vault_root=base / "vault", device_id="SYNTH-PC", environment_id="antigravity-cli", index_only=True,
            )
            q_idx = ro_idx.query_context(task_family="research_audit", query="multi-lot", limit=20)
            run_map_sql = {r["run_id"]: r.get("strategy_reconciliation") for r in q_sql["relevant_runs"]}
            run_map_reb = {r["run_id"]: r.get("strategy_reconciliation") for r in q_reb["relevant_runs"]}
            run_map_ro = {r["run_id"]: r.get("strategy_reconciliation") for r in q_ro["relevant_runs"]}
            run_map_idx = {r["run_id"]: r.get("strategy_reconciliation") for r in q_idx["relevant_runs"]}
            record(
                results, "B24_SQLITE_RO_COMPACT_REBUILD_PARITY",
                run_map_sql == run_map_reb == run_map_ro == run_map_idx
                and q_sql["excluded_superseded_lessons"] == q_ro["excluded_superseded_lessons"]
                and len(q_sql["excluded_superseded_lessons"]) == 1,
                f"excl_len={len(q_sql['excluded_superseded_lessons'])}",
            )
        finally:
            v.close()

        # 0.13 -> current SQLite cache auto-rebuild verification
        conn_13 = sqlite3.connect(str(cfg.cache_db))
        conn_13.execute("UPDATE meta SET value='0.13' WHERE key='cache_schema'")
        conn_13.commit()
        conn_13.close()
        v2 = AWAVault(cfg, acceptance_verifier=_sim_acc_verifier, verification_verifier=_sim_ver_verifier)
        ver_after = v2.conn.execute("SELECT value FROM meta WHERE key='cache_schema'").fetchone()[0]
        v2.close()
        record(results, "B25_CACHE_013_TO_014_AUTO_REBUILD", tuple(int(x) for x in CACHE_VERSION.split(".")) >= (0, 14) and ver_after == CACHE_VERSION, f"CACHE_VERSION={CACHE_VERSION}, rebuilt={ver_after}")

        # B7: Standalone validate-event without Vault/config + --allow-degraded without Vault
        ev_file = base / "2026" / "12" / "01JZZZZ00000000000000B0099__run.recommended__r__synth_block_b__antigravity-cli.json"
        ev_file.parent.mkdir(parents=True, exist_ok=True)
        ev_file.write_text(json.dumps(_ev("01JZZZZ00000000000000B0099", "run.recommended", rid, valid_rec)), encoding="utf-8")
        no_cfg_env = {k: v for k, v in os.environ.items() if k not in ("AWA_CONFIG_PATH", "AWA_ISOLATED_ROOT")}
        no_cfg_env["AWA_ISOLATED_ROOT"] = str(base / "no_vault_here")
        p_val = _run_cli(["validate-event", str(ev_file)], env=no_cfg_env, check=True)
        p_deg = _run_cli(["status", "--allow-degraded"], env=no_cfg_env, check=True)
        d_val = json.loads(p_val.stdout)
        d_deg = json.loads(p_deg.stdout)
        record(
            results, "B26_PORTABILITY_WITHOUT_VAULT_OR_CONFIG",
            d_val["valid"] is True and d_deg["degraded_mode"] is True and d_deg["can_continue_without_persistence"] is True,
            f"val={d_val['valid']} deg={d_deg}",
        )

    return results


def main() -> None:
    res = run_all_checks()
    if "--report-json" in sys.argv:
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return
    failed = [r for r in res if not r["ok"]]
    if failed:
        for item in failed:
            print(f"FAIL {item['id']}: {item['detail']}", file=sys.stderr)
        raise SystemExit(1)
    print(f"AWA v{VERSION} RC4 Block B deterministic test ({len(res)}/{len(res)} checks): PASS")


if __name__ == "__main__":
    main()
