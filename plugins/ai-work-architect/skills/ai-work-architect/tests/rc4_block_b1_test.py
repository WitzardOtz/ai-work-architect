#!/usr/bin/env python3
"""Deterministic validation suite for AWA 0.8.0 RC4 Block B.1 (B1-A through B1-E).

Stdlib only. Verifies all anomalies from independent review and §5-§9, §16:
- B1-A: Executed vs planned strategy accounting, no fallback from planned_strategy to final_strategy,
        abandoned planned delegation, unknown actual strategy vs quantitative completeness.
- B1-B: Rework vs return-to-direct distinction across all 7 minimal cases (no rework, partial rework,
        full rework, switch for remaining lots, incompatible signals -> INCONSISTENT).
- B1-C: Joint temporal coherence (occurred_at, decided_at, recorded_at, first_exec_occurred_at),
        missing strategy_budget denied probative_pre_execution, deferred_recording preserved.
- B1-D: Relational validation & deduplication of missed_opportunities (ghost step, duplicate,
        chosen_strategy mismatch excluded; distinct alternatives/reroutes preserved).
- B1-E: Verifiable measured savings (boolean-only MEASURED -> DECLARED_UNVERIFIED; full 8-term
        comparative evidence -> MEASURED_VERIFIED; duration/tokens/money/human/integration separated).
- Full parity across validate_event, direct reconciliation, CLI, AWAVault SQLite, ReadOnlyVaultReader,
  query_context, compact, rebuild_cache, and 0.14->0.15 cache auto-rebuild.
"""
from __future__ import annotations

import copy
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


def _ev(eid: str, etype: str, rid: str | None, payload: Dict[str, Any], *, occurred_at: str = TS0) -> Dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "event_id": eid,
        "occurred_at": occurred_at,
        "event_type": etype,
        "architect_version": VERSION,
        "environment": "antigravity-cli",
        "device_id": "SYNTH-PC",
        "run_id": rid,
        "project_id": "SYNTH_B1",
        "task_family": "block_b1_test",
        "summary": f"SYNTH B1: {etype}",
        "payload": payload,
    }


def _spec(rec: str, sel: str, sm: str = "deliberate", basis: str = "verified_in_session") -> Dict[str, Any]:
    return {"recommended": rec, "selectable": sel, "selection_mode": sm, "capability_basis": basis}


def _exec_spec(used: str, sm: str = "deliberate", obs: str = "MEASURED") -> Dict[str, Any]:
    return {"used": used, "selection_mode": sm, "observability": obs}


def _run_cli(args: List[str], *, env: Dict[str, str], check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(CLI + args, env=env, capture_output=True, text=True, check=check)


def run_all_checks() -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    rid = "R_01JZZZZ0000000000000B10000"

    rec_del = {
        "plan_id": "P_B1_DEL",
        "reconciliation_level": "STEP_RECONCILED",
        "budget_timing": {"recording_mode": "pre_execution", "decided_at": TS0, "before_onerous_work": True},
        "planned_steps": [{
            "step_id": "S_LOT",
            "planned_units": {"logical_units": 40, "batches": 2},
            "strategy_budget": {
                "direct_estimate": "high",
                "best_alternative": {"strategy": "DELEGATE", "estimate": "low", "selectable": True, "adequate_quality": True},
                "verification_integration_estimate": "low",
                "alternatives_evaluated": True,
                "decision": {
                    "strategy": "DELEGATE",
                    "resource": _spec("economy_model", "economy_model"),
                    "effort": _spec("reduced", "reduced"),
                    "aggregation": "batched",
                    "verification": "sampled",
                },
                "rationale": "Delegate 40 homogeneous checks in 2 batches.",
            },
        }],
    }
    exe_direct_only = {
        "reconciles_plan_id": "P_B1_DEL",
        "reconciliation_level": "STEP_RECONCILED",
        "executed_units": [{
            "exec_id": "E_DIR",
            "linked_step_ids": ["S_LOT"],
            "relation_to_plan": "1:1",
            "actual_units": {"logical_units": 40, "batches_executed": 1, "delivered_units": 40},
            "strategy_outcome": {"actual_strategy": "DIRECT", "result_usability": "usable", "repeat_choice": "yes", "resource": _exec_spec("current_model")},
        }],
        "telemetry_raw": {"measurement_status": "MEASURED", "elapsed_wall_s": 14.2},
        "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "40/40", "execution_status": "COMPLETED"},
    }

    # -------------------------------------------------------------------------
    # B1-A: Executed vs planned strategy accounting & unknown strategy
    # -------------------------------------------------------------------------
    # Case 1 (Review R1a): Planned DELEGATE, executed ONLY DIRECT -> 0 delegations
    r1a = reconcile_run_plan_and_execution(rec_del, exe_direct_only)
    sr1a = r1a["strategy_reconciliation"]
    lot1a = sr1a["lot_reconciliation"][0]
    record(
        results, "B1_A01_PLANNED_DELEGATE_EXECUTED_DIRECT",
        sr1a["summary"]["delegated_lots_count"] == 0
        and sr1a["summary"]["attempted_delegations_count"] == 0
        and sr1a["summary"]["abandoned_planned_delegations_count"] == 1
        and sr1a["summary"]["planned_strategy_counts"]["DELEGATE"] == 1
        and sr1a["summary"]["executed_strategy_counts"]["DIRECT"] == 1
        and lot1a["actual_strategies"] == ["DIRECT"]
        and lot1a["final_strategy"] == "DIRECT"
        and lot1a["delegation_outcome_class"] == "PLANNED_NOT_ATTEMPTED"
        and lot1a["strategy_deviated"] is True,
        str(sr1a["summary"]),
    )

    # Case 2 (Review R1b): Missing strategy_outcome -> final_strategy=None, UNKNOWN, quant VERIFIED, strategy PARTIAL
    exe_no_so = copy.deepcopy(exe_direct_only)
    del exe_no_so["executed_units"][0]["strategy_outcome"]
    r1b = reconcile_run_plan_and_execution(rec_del, exe_no_so)
    sr1b = r1b["strategy_reconciliation"]
    lot1b = sr1b["lot_reconciliation"][0]
    record(
        results, "B1_A02_MISSING_STRATEGY_OUTCOME_STAYS_UNKNOWN",
        r1b["quantitative_verification"] == "VERIFIED"
        and r1b["status"] == "PARTIAL"
        and sr1b["strategy_verification_status"] == "PARTIAL"
        and "missing_strategy_outcome_for_executed_lot" in sr1b["strategy_verification_limits"]
        and lot1b["final_strategy"] is None
        and lot1b["actual_strategy_status"] == "UNKNOWN"
        and sr1b["summary"]["delegated_lots_count"] == 0
        and sr1b["summary"]["unknown_actual_strategy_lots_count"] == 1
        and sr1b["summary"]["final_strategy_counts"]["UNKNOWN"] == 1,
        str(sr1b),
    )

    # Case 3: Attempted failed DELEGATE then DIRECT -> both visible, 1 delegated lot, intermediate strategy tracked
    exe_att_fail = {
        "reconciles_plan_id": "P_B1_DEL",
        "reconciliation_level": "STEP_RECONCILED",
        "executed_units": [
            {
                "exec_id": "E1_DEL", "linked_step_ids": ["S_LOT"], "relation_to_plan": "1:1", "superseded": True,
                "actual_units": {"logical_units": 20, "batches_executed": 1, "delivered_units": 0},
                "strategy_outcome": {"actual_strategy": "DELEGATE", "result_usability": "unusable", "repeat_choice": "no", "rework_performed": True, "rework_scope": "full", "resource": _exec_spec("economy_model")},
            },
            {
                "exec_id": "E2_DIR", "linked_step_ids": ["S_LOT"], "relation_to_plan": "REPLACED",
                "actual_units": {"logical_units": 40, "batches_executed": 1, "delivered_units": 40},
                "strategy_outcome": {"actual_strategy": "DIRECT", "result_usability": "usable", "repeat_choice": "with_changes", "rework_performed": True, "rework_scope": "full", "returned_to_direct": True, "resource": _exec_spec("current_model")},
            },
        ],
        "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "40/40", "execution_status": "COMPLETED"},
    }
    r1a_int = reconcile_run_plan_and_execution(rec_del, exe_att_fail)
    lot_int = r1a_int["strategy_reconciliation"]["lot_reconciliation"][0]
    record(
        results, "B1_A03_ATTEMPTED_FAILED_DELEGATION_AND_INTERMEDIATE",
        lot_int["actual_strategies"] == ["DELEGATE", "DIRECT"]
        and lot_int["intermediate_strategies"] == ["DELEGATE"]
        and lot_int["final_strategy"] == "DIRECT"
        and lot_int["delegation_attempted"] is True
        and r1a_int["strategy_reconciliation"]["summary"]["delegated_lots_count"] == 1
        and r1a_int["strategy_reconciliation"]["summary"]["full_rework_delegations_count"] == 1,
        str(lot_int),
    )

    # Case 4: Anti-double-counting on multi-batch 1:N_split DELEGATE for one logical lot
    exe_split_del = {
        "reconciles_plan_id": "P_B1_DEL",
        "reconciliation_level": "STEP_RECONCILED",
        "executed_units": [
            {
                "exec_id": "E_B1", "linked_step_ids": ["S_LOT"], "relation_to_plan": "1:N_split",
                "actual_units": {"logical_units": 20, "batches_executed": 1, "delivered_units": 20},
                "strategy_outcome": {"actual_strategy": "DELEGATE", "result_usability": "usable", "repeat_choice": "yes", "rework_performed": False, "rework_scope": "none", "resource": _exec_spec("economy_model")},
            },
            {
                "exec_id": "E_B2", "linked_step_ids": ["S_LOT"], "relation_to_plan": "1:N_split",
                "actual_units": {"logical_units": 20, "batches_executed": 1, "delivered_units": 20},
                "strategy_outcome": {"actual_strategy": "DELEGATE", "result_usability": "usable", "repeat_choice": "yes", "rework_performed": False, "rework_scope": "none", "resource": _exec_spec("economy_model")},
            },
        ],
        "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "40/40", "execution_status": "COMPLETED"},
    }
    r1a_nodup = reconcile_run_plan_and_execution(rec_del, exe_split_del)
    sr_nodup = r1a_nodup["strategy_reconciliation"]
    record(
        results, "B1_A04_NO_DOUBLE_COUNT_MULTI_UNIT_SAME_LOT",
        sr_nodup["summary"]["delegated_lots_count"] == 1
        and sr_nodup["summary"]["executed_strategy_counts"]["DELEGATE"] == 1
        and sr_nodup["lot_reconciliation"][0]["delegation_outcome_class"] == "COMPLETED_USABLE"
        and sr_nodup["lot_reconciliation"][0]["full_rework_delegation"] is False,
        str(sr_nodup["summary"]),
    )

    # -------------------------------------------------------------------------
    # B1-B: Rework vs return-to-direct & incompatible signals (§6.3 table)
    # -------------------------------------------------------------------------
    # Partial rework: lot 1 delivered 20 usable, lot 2 reworked 20 with partial scope
    exe_partial_ok = {
        "reconciles_plan_id": "P_B1_DEL",
        "reconciliation_level": "STEP_RECONCILED",
        "executed_units": [
            {
                "exec_id": "E_P1", "linked_step_ids": ["S_LOT"], "relation_to_plan": "1:N_split",
                "actual_units": {"logical_units": 40, "batches_executed": 2, "delivered_units": 40},
                "strategy_outcome": {"actual_strategy": "DELEGATE", "result_usability": "partial", "repeat_choice": "with_changes", "rework_performed": False, "rework_scope": "none", "resource": _exec_spec("economy_model")},
            },
            {
                "exec_id": "E_P2", "linked_step_ids": ["S_LOT"], "relation_to_plan": "REWORK",
                "actual_units": {"logical_units": 10, "batches_executed": 1, "delivered_units": 10},
                "strategy_outcome": {"actual_strategy": "DIRECT", "result_usability": "usable", "repeat_choice": "with_changes", "rework_performed": True, "rework_scope": "partial", "returned_to_direct": True, "resource": _exec_spec("current_model")},
            },
        ],
        "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "40/40", "execution_status": "COMPLETED"},
    }
    r1b_part = reconcile_run_plan_and_execution(rec_del, exe_partial_ok)
    lot_part = r1b_part["strategy_reconciliation"]["lot_reconciliation"][0]
    record(
        results, "B1_B01_PARTIAL_REWORK_DISTINGUISHED",
        r1b_part["status"] == "VERIFIED"
        and lot_part["partial_rework_delegation"] is True
        and lot_part["full_rework_delegation"] is False
        and lot_part["delegation_outcome_class"] == "COMPLETED_PARTIAL_REWORK",
        str(lot_part),
    )

    # Return to DIRECT for remaining lots only (no rework!)
    exe_switch_rem = {
        "reconciles_plan_id": "P_B1_DEL",
        "reconciliation_level": "STEP_RECONCILED",
        "executed_units": [
            {
                "exec_id": "E_SW1", "linked_step_ids": ["S_LOT"], "relation_to_plan": "1:N_split",
                "actual_units": {"logical_units": 20, "batches_executed": 1, "delivered_units": 20},
                "strategy_outcome": {"actual_strategy": "DELEGATE", "result_usability": "usable", "repeat_choice": "with_changes", "rework_performed": False, "rework_scope": "none", "resource": _exec_spec("economy_model")},
            },
            {
                "exec_id": "E_SW2", "linked_step_ids": ["S_LOT"], "relation_to_plan": "1:N_split",
                "actual_units": {"logical_units": 20, "batches_executed": 1, "delivered_units": 20},
                "strategy_outcome": {"actual_strategy": "DIRECT", "result_usability": "usable", "repeat_choice": "with_changes", "rework_performed": False, "rework_scope": "none", "returned_to_direct": True, "resource": _exec_spec("current_model")},
            },
        ],
        "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "40/40", "execution_status": "COMPLETED"},
    }
    r1b_sw = reconcile_run_plan_and_execution(rec_del, exe_switch_rem)
    lot_sw = r1b_sw["strategy_reconciliation"]["lot_reconciliation"][0]
    record(
        results, "B1_B02_SWITCH_TO_DIRECT_REMAINING_NO_REWORK",
        r1b_sw["status"] == "VERIFIED"
        and lot_sw["returned_to_direct"] is True
        and lot_sw["rework_performed"] is False
        and lot_sw["full_rework_delegation"] is False
        and lot_sw["partial_rework_delegation"] is False
        and lot_sw["delegation_outcome_class"] == "SWITCHED_FOR_REMAINING",
        str(lot_sw),
    )

    # Incompatible signals (Review R1c: discarded 0-delivered delegation + full replacement marked partial)
    exe_r1c = copy.deepcopy(exe_att_fail)
    exe_r1c["executed_units"][0]["strategy_outcome"]["rework_scope"] = "partial"
    exe_r1c["executed_units"][1]["strategy_outcome"]["rework_scope"] = "partial"
    r1c = reconcile_run_plan_and_execution(rec_del, exe_r1c)
    record(
        results, "B1_B03_INCOMPATIBLE_REWORK_R1C_INCONSISTENT",
        r1c["status"] == "INCONSISTENT"
        and r1c["strategy_reconciliation"]["lot_reconciliation"][0]["full_rework_delegation"] is False
        and r1c["strategy_reconciliation"]["lot_reconciliation"][0]["delegation_outcome_class"] == "INCONSISTENT"
        and any("incompatible_rework_signals" in e for e in r1c["errors"]),
        str(r1c),
    )

    # Incompatible signals (Review R1d: DIRECT-only execution claiming returned_to_direct=True)
    exe_r1d = copy.deepcopy(exe_direct_only)
    exe_r1d["executed_units"][0]["strategy_outcome"].update({"returned_to_direct": True, "rework_scope": "none", "rework_performed": False})
    r1d = reconcile_run_plan_and_execution(rec_del, exe_r1d)
    record(
        results, "B1_B04_RETURNED_TO_DIRECT_WITHOUT_DELEGATE_R1D_INCONSISTENT",
        r1d["status"] == "INCONSISTENT"
        and r1d["strategy_reconciliation"]["lot_reconciliation"][0]["full_rework_delegation"] is False
        and any("returned_to_direct_without_attempted_non_direct_execution" in e for e in r1d["errors"]),
        str(r1d),
    )

    # -------------------------------------------------------------------------
    # B1-C: Temporal & completeness coherence of budget (Review R3a & R3b)
    # -------------------------------------------------------------------------
    rec_r3a = copy.deepcopy(rec_del)
    rec_r3a["budget_timing"] = {"recording_mode": "pre_execution", "decided_at": TS2, "recorded_at": TS3, "before_onerous_work": True}
    errs_r3a_ev = validate_event(_ev("01JZZZZ0000000000000B10001", "run.recommended", rid, rec_r3a, occurred_at=TS0))
    r3a = reconcile_run_plan_and_execution(
        rec_r3a, exe_direct_only,
        rec_events_meta=[{"event_id": "01JZZZZ0000000000000B10001", "occurred_at": TS0, "payload": rec_r3a}],
        first_exec_occurred_at=TS1,
    )
    sr3a = r3a["strategy_reconciliation"]
    record(
        results, "B1_C01_TEMPORAL_PARADOX_R3A_REJECTED",
        any("occurred_at" in e for e in errs_r3a_ev)
        and r3a["status"] == "INCONSISTENT"
        and sr3a["budget_timeliness"] == "INCONSISTENT"
        and sr3a["probative_pre_execution"] is False,
        f"ev_errs={errs_r3a_ev} sr={sr3a}",
    )

    rec_r3b = copy.deepcopy(rec_del)
    del rec_r3b["planned_steps"][0]["strategy_budget"]
    r3b = reconcile_run_plan_and_execution(
        rec_r3b, exe_direct_only,
        rec_events_meta=[{"event_id": "01JZZZZ0000000000000B10002", "occurred_at": TS0, "payload": rec_r3b}],
        first_exec_occurred_at=TS1,
    )
    sr3b = r3b["strategy_reconciliation"]
    record(
        results, "B1_C02_MISSING_BUDGET_NOT_PROBATIVE_R3B",
        sr3b["budget_completeness"] == "MISSING"
        and sr3b["probative_pre_execution"] is False
        and sr3b["strategy_verification_status"] == "PARTIAL"
        and "comparative_budget_missing_or_incomplete" in sr3b["strategy_verification_limits"],
        str(sr3b),
    )

    r3_ok = reconcile_run_plan_and_execution(
        rec_del, exe_direct_only,
        rec_events_meta=[{"event_id": "01JZZZZ0000000000000B10003", "occurred_at": TS0, "payload": rec_del}],
        first_exec_occurred_at=TS1,
    )
    record(
        results, "B1_C03_VALID_PRE_EXECUTION_WITH_TIMESTAMPS",
        r3_ok["strategy_reconciliation"]["budget_timeliness"] == "PRE_EXECUTION"
        and r3_ok["strategy_reconciliation"]["budget_completeness"] == "COMPLETE"
        and r3_ok["strategy_reconciliation"]["probative_pre_execution"] is True,
        str(r3_ok["strategy_reconciliation"]),
    )

    rec_def = copy.deepcopy(rec_del)
    rec_def["budget_timing"] = {"recording_mode": "deferred_recording", "decided_at": TS0, "recorded_at": TS2, "reason_if_deferred": "read-only session"}
    r3_def = reconcile_run_plan_and_execution(
        rec_def, exe_direct_only,
        rec_events_meta=[{"event_id": "01JZZZZ0000000000000B10004", "occurred_at": TS2, "payload": rec_def}],
        first_exec_occurred_at=TS1,
    )
    record(
        results, "B1_C04_DEFERRED_RECORDING_NON_PROBATIVE",
        r3_def["strategy_reconciliation"]["budget_timeliness"] == "DEFERRED_RECORDING"
        and r3_def["strategy_reconciliation"]["deferred_recording_attested"] is True
        and r3_def["strategy_reconciliation"]["probative_pre_execution"] is False,
        str(r3_def["strategy_reconciliation"]),
    )

    # -------------------------------------------------------------------------
    # B1-D: Relational validation & deduplication of missed_opportunities (R2a-R2c)
    # -------------------------------------------------------------------------
    opp_base = {
        "step_id": "S_LOT", "chosen_strategy": "DIRECT", "alternative_strategy": "DELEGATE",
        "alternative_resource": "economy_model", "alternative_selectable": True,
        "alternative_adequate_quality": True, "net_convenient_after_overhead": True,
        "evidence_mode": "known_test_alternative", "status": "RECORDED",
    }
    exe_r2 = copy.deepcopy(exe_direct_only)
    exe_r2["missed_opportunities"] = [
        {**opp_base, "step_id": "GHOST"},                                              # R2a: unknown step -> excluded
        copy.deepcopy(opp_base),                                                        # valid
        copy.deepcopy(opp_base),                                                        # R2b: exact duplicate -> ignored
        {**opp_base, "chosen_strategy": "DETERMINISTIC"},                               # R2c: chosen mismatch -> excluded
        {**opp_base, "alternative_strategy": "DETERMINISTIC", "alternative_resource": "tool"},  # distinct alternative on same lot -> preserved
    ]
    r2_res = reconcile_run_plan_and_execution(rec_del, exe_r2)
    s2 = r2_res["strategy_reconciliation"]["summary"]
    record(
        results, "B1_D01_GHOST_DUPLICATE_MISMATCH_EXCLUDED_DISTINCT_KEPT",
        s2["missed_opportunities_counted"] == 2
        and s2["unresolved_or_inconsistent_opportunities_count"] == 2
        and s2["duplicate_opportunities_ignored_count"] == 1
        and r2_res["strategy_reconciliation"]["strategy_verification_status"] == "PARTIAL",
        str(s2),
    )

    # -------------------------------------------------------------------------
    # B1-E: Verifiable measured savings vs boolean-only declaration (Review R4)
    # -------------------------------------------------------------------------
    exe_r4 = copy.deepcopy(exe_direct_only)
    exe_r4["telemetry_raw"] = {"measurement_status": "MEASURED", "input_tokens": 5}
    exe_r4["economic_comparison"] = {"savings_claim_status": "MEASURED", "has_direct_measured_baseline": True}
    r4 = reconcile_run_plan_and_execution(rec_del, exe_r4)
    sr4 = r4["strategy_reconciliation"]
    record(
        results, "B1_E01_BOOLEAN_ONLY_SAVINGS_NOT_VERIFIED_R4",
        sr4["declared_savings_claim_status"] == "MEASURED"
        and sr4["savings_verification_status"] == "DECLARED_UNVERIFIED"
        and sr4["savings_claim_status"] == "DECLARED_UNVERIFIED"
        and "unverified_declared_measured_savings" in sr4["strategy_verification_limits"]
        and len(sr4["savings_verification_limits"]) >= 6,
        str(sr4),
    )

    exe_ec_full = copy.deepcopy(exe_direct_only)
    exe_ec_full["telemetry_raw"] = {"measurement_status": "MEASURED", "input_tokens": 12000, "output_tokens": 1000, "elapsed_wall_s": 14.2}
    exe_ec_full["economic_comparison"] = {
        "savings_claim_status": "MEASURED",
        "has_direct_measured_baseline": True,
        "baseline_value": 45000,
        "observed_value": 12000,
        "metric_unit": "input_tokens",
        "data_source": "codex_session_telemetry",
        "comparison_scope": "total_run_including_verification",
        "comparable_conditions": True,
        "quality_equivalent_verified": True,
        "overhead_included": True,
    }
    r4_full = reconcile_run_plan_and_execution(
        rec_del, exe_ec_full,
        rec_events_meta=[{"event_id": "01JZZZZ0000000000000B10005", "occurred_at": TS0, "payload": rec_del}],
        first_exec_occurred_at=TS1,
    )
    sr4f = r4_full["strategy_reconciliation"]
    record(
        results, "B1_E02_FULL_COMPARATIVE_SAVINGS_VERIFIED",
        r4_full["status"] == "VERIFIED"
        and sr4f["savings_verification_status"] == "MEASURED_VERIFIED"
        and sr4f["savings_claim_status"] == "MEASURED"
        and sr4f["telemetry_dimensions"]["tokens_observed"] is True
        and sr4f["telemetry_dimensions"]["duration_observed"] is True
        and sr4f["telemetry_dimensions"]["monetary_verified_observed"] is False,
        str(sr4f),
    )

    exe_ec_bad_mon = copy.deepcopy(exe_ec_full)
    exe_ec_bad_mon["economic_comparison"]["metric_unit"] = "eur"
    errs_mon = validate_event(_ev("01JZZZZ0000000000000B10006", "run.execution", rid, exe_ec_bad_mon))
    record(results, "B1_E03_MONETARY_METRIC_REQUIRES_VERIFIED_TARIFF", any("monetary_tariff_verified" in e for e in errs_mon), str(errs_mon))

    # -------------------------------------------------------------------------
    # End-to-end Vault, CLI, ReadOnlyVaultReader, compact, rebuild_cache & 0.14->0.15
    # -------------------------------------------------------------------------
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        cfg = AWAConfig(
            mode="LOCAL", vault_root=str(base / "vault"), device_id="SYNTH-PC",
            environment_id="antigravity-cli", config_path=base / "cfg.json",
            cache_db=str(base / "cache.db"), isolated_root=str(base),
        )
        cfg.save()
        env_cli = {k: v for k, v in os.environ.items() if k not in ("AWA_CONFIG_PATH", "AWA_ISOLATED_ROOT")}
        env_cli["AWA_CONFIG_PATH"] = str(base / "cfg.json")
        env_cli["AWA_ISOLATED_ROOT"] = str(base)

        v = AWAVault(cfg)
        try:
            r_run = v.start_run(project_id="B1_PARITY", task_family="block_b1_test", description="Parity check")["run_id"]
            v.write_event("run.recommended", run_id=r_run, occurred_at=TS0, summary="rec", payload=rec_del)
            v.write_event("run.execution", run_id=r_run, occurred_at=TS1, summary="exe", payload=exe_ec_full)
            v.compact()

            q_sql = v.query_context(task_family="block_b1_test", limit=10)
            v.rebuild_cache()
            q_reb = v.query_context(task_family="block_b1_test", limit=10)
            ro = ReadOnlyVaultReader(vault_root=base / "vault", device_id="SYNTH-PC", environment_id="antigravity-cli", isolated_root=base)
            q_ro = ro.query_context(task_family="block_b1_test", limit=10)
            ro_idx = ReadOnlyVaultReader(vault_root=base / "vault", device_id="SYNTH-PC", environment_id="antigravity-cli", index_only=True, isolated_root=base)
            q_idx = ro_idx.query_context(task_family="block_b1_test", limit=10)

            p_cli = _run_cli(["--read-only", "query-context", "--task-family", "block_b1_test", "--limit", "10"], env=env_cli)
            q_cli = json.loads(p_cli.stdout)

            sr_sql = q_sql["relevant_runs"][0]["strategy_reconciliation"]
            sr_reb = q_reb["relevant_runs"][0]["strategy_reconciliation"]
            sr_ro = q_ro["relevant_runs"][0]["strategy_reconciliation"]
            sr_idx = q_idx["relevant_runs"][0]["strategy_reconciliation"]
            sr_cli = q_cli["relevant_runs"][0]["strategy_reconciliation"]
            record(
                results, "B1_PARITY_SQLITE_RO_CLI_COMPACT_REBUILD",
                sr_sql == sr_reb == sr_ro == sr_idx == sr_cli
                and sr_sql["savings_verification_status"] == "MEASURED_VERIFIED"
                and sr_sql["summary"]["delegated_lots_count"] == 0
                and sr_sql["summary"]["abandoned_planned_delegations_count"] == 1,
                f"delegated={sr_sql['summary']['delegated_lots_count']}",
            )
        finally:
            v.close()

        conn_14 = sqlite3.connect(str(cfg.cache_db))
        conn_14.execute("UPDATE meta SET value='0.14' WHERE key='cache_schema'")
        conn_14.commit()
        conn_14.close()
        v2 = AWAVault(cfg)
        ver_rebuilt = v2.conn.execute("SELECT value FROM meta WHERE key='cache_schema'").fetchone()[0]
        v2.close()
        record(
            results, "B1_CACHE_014_TO_015_AUTO_REBUILD",
            tuple(int(x) for x in CACHE_VERSION.split(".")) >= (0, 15) and ver_rebuilt == CACHE_VERSION,
            f"CACHE_VERSION={CACHE_VERSION} rebuilt={ver_rebuilt}",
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
    print(f"AWA v{VERSION} RC4 Block B.1 deterministic test ({len(res)}/{len(res)} checks): PASS")


if __name__ == "__main__":
    main()
