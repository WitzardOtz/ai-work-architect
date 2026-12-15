#!/usr/bin/env python3
"""Permanent exhaustive combinatorial & parity test suite for AWA 0.8.0 RC4 Block B final.

Stdlib only. Verifies:
- Unified coverage rule across execution -> lot -> run and all projections:
  a dimension is VERIFIED iff all pertinent parts are documented sufficiently & coherently;
  unknown parts stay unknown across aggregation.
- Minimum review regressions: 20/40 split (both orders), delegation documented + unknown unit
  (both orders), multi-lot propagation to run, full positive controls (non-trivial VERIFIED).
- Exhaustive combinatorial property test over all 2^N missing-outcome masks (N=2,3,4),
  multi-lot pairs/triplets, N:1_merged shared units, REPLACED/superseded, and REWORK,
  verified against an independent expected oracle, plus monotonicity checks.
- Contradictions remain INCONSISTENT even alongside missing data.
- Legacy historical runs and lightweight SUMMARY runs remain unaffected.
- Full projection parity: direct reconciliation, AWAVault SQLite, ReadOnlyVaultReader
  (full and index-only), awa_cli.py --read-only, compact(), rebuild_cache(), and 0.15->0.16
  automatic stale cache rebuild.
"""
from __future__ import annotations

import copy
import itertools
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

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
        "project_id": "SYNTH_B_FINAL",
        "task_family": "block_b_final_test",
        "summary": f"SYNTH B FINAL: {etype}",
        "payload": payload,
    }


def _spec(rec: str, sel: str, sm: str = "deliberate", basis: str = "verified_in_session") -> Dict[str, Any]:
    return {"recommended": rec, "selectable": sel, "selection_mode": sm, "capability_basis": basis}


def _exec_spec(used: str, sm: str = "deliberate", obs: str = "MEASURED") -> Dict[str, Any]:
    return {"used": used, "selection_mode": sm, "observability": obs}


def _budget(strategy: str = "DELEGATE") -> Dict[str, Any]:
    alt = "DIRECT" if strategy != "DIRECT" else "DELEGATE"
    out: Dict[str, Any] = {
        "direct_estimate": "high" if strategy != "DIRECT" else "low",
        "best_alternative": {
            "strategy": alt if strategy == "DIRECT" else strategy,
            "estimate": "low",
            "selectable": (strategy != "BLOCKED"),
            "adequate_quality": True,
        },
        "verification_integration_estimate": "low",
        "alternatives_evaluated": True,
        "decision": {
            "strategy": strategy,
            "resource": _spec(
                "economy_model" if strategy == "DELEGATE" else ("tool" if strategy == "DETERMINISTIC" else "current_model"),
                "unavailable" if strategy == "BLOCKED" else ("economy_model" if strategy == "DELEGATE" else ("tool" if strategy == "DETERMINISTIC" else "current_model")),
                sm=("unavailable" if strategy == "BLOCKED" else "deliberate"),
            ),
            "effort": _spec("reduced", "reduced"),
            "aggregation": "batched" if strategy != "DIRECT" else "single",
            "verification": "sampled",
        },
        "rationale": f"Evaluated comparative budget choosing {strategy}.",
    }
    if strategy == "BLOCKED":
        out["decision"]["blocker_reason"] = "Capability unavailable in runtime"
    return out


def _outcome(
    strategy: str,
    *,
    usability: str = "usable",
    repeat_choice: str = "yes",
    rework_performed: bool = False,
    rework_scope: str = "none",
    returned_to_direct: bool = False,
) -> Dict[str, Any]:
    res_used = {
        "DELEGATE": "economy_model",
        "DETERMINISTIC": "tool",
        "DIRECT": "current_model",
        "BLOCKED": "unavailable",
    }.get(strategy, "current_model")
    sm = "unavailable" if strategy == "BLOCKED" else "deliberate"
    obs = "UNAVAILABLE" if strategy == "BLOCKED" else "MEASURED"
    return {
        "actual_strategy": strategy,
        "result_usability": usability,
        "repeat_choice": repeat_choice,
        "rework_performed": rework_performed,
        "rework_scope": rework_scope,
        "returned_to_direct": returned_to_direct,
        "resource": _exec_spec(res_used, sm=sm, obs=obs),
    }


def _unit(
    eid: str,
    step_ids: List[str],
    rel: str,
    lu: int,
    *,
    delivered: Optional[int] = None,
    reused: Optional[int] = None,
    superseded: bool = False,
    strategy: Optional[str] = None,
    usability: str = "usable",
    rework_performed: bool = False,
    rework_scope: str = "none",
    returned_to_direct: bool = False,
) -> Dict[str, Any]:
    au: Dict[str, Any] = {
        "logical_units": lu,
        "batches_executed": 1,
        "delivered_units": lu if delivered is None else delivered,
    }
    if reused is not None:
        au["reused_units"] = reused
    u: Dict[str, Any] = {
        "exec_id": eid,
        "linked_step_ids": list(step_ids),
        "relation_to_plan": rel,
        "actual_units": au,
    }
    if superseded:
        u["superseded"] = True
    if strategy is not None:
        u["strategy_outcome"] = _outcome(
            strategy,
            usability=usability,
            repeat_choice=("no" if usability == "unusable" else ("with_changes" if strategy != "DELEGATE" else "yes")),
            rework_performed=rework_performed,
            rework_scope=rework_scope,
            returned_to_direct=returned_to_direct,
        )
    return u


def _make_run(
    steps: List[Tuple[str, str, int]],
    units: List[Dict[str, Any]],
    *,
    total_den: Optional[int] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    rec = {
        "plan_id": "P_B_FINAL_SYNTH",
        "reconciliation_level": "STEP_RECONCILED",
        "budget_timing": {"recording_mode": "pre_execution", "decided_at": TS0, "before_onerous_work": True},
        "planned_steps": [
            {
                "step_id": sid,
                "planned_units": {"logical_units": lu, "batches": 1},
                "strategy_budget": _budget(pstrat),
            }
            for sid, pstrat, lu in steps
        ],
    }
    if total_den is None:
        total_den = sum(lu for _, _, lu in steps)
    exe = {
        "reconciles_plan_id": "P_B_FINAL_SYNTH",
        "reconciliation_level": "STEP_RECONCILED",
        "executed_units": units,
        "verification_results": {
            "process_executed": True,
            "output_produced": True,
            "completeness_ratio": f"{total_den}/{total_den}",
            "execution_status": "COMPLETED",
        },
    }
    return rec, exe


def _independent_oracle(rec: Dict[str, Any], exe: Dict[str, Any]) -> Dict[str, Any]:
    """Independent reference specification evaluator (no shared logic with awa_vault)."""
    steps = rec.get("planned_steps") or []
    units = exe.get("executed_units") or []

    def has_strat(u: Dict[str, Any]) -> bool:
        so = u.get("strategy_outcome")
        return isinstance(so, dict) and isinstance(so.get("actual_strategy"), str) and bool(so["actual_strategy"].strip())

    lot_expectations: Dict[str, Dict[str, Any]] = {}
    all_lots_verified = True
    any_lot_inconsistent = False

    for st in steps:
        sid = st["step_id"]
        planned_strat = ((st.get("strategy_budget") or {}).get("decision") or {}).get("strategy")
        l_units = [u for u in units if sid in (u.get("linked_step_ids") or [])]
        total_exec = len(l_units)
        doc_units = [u for u in l_units if has_strat(u)]
        doc_exec = len(doc_units)
        missing_exec = total_exec - doc_exec
        cov_complete = (total_exec > 0 and missing_exec == 0)
        strats = [u["strategy_outcome"]["actual_strategy"] for u in doc_units]

        # Contradictions (same minimal invariants expected by spec)
        returned = any(u["strategy_outcome"].get("returned_to_direct") is True for u in doc_units) or (
            "DELEGATE" in strats
            and any(u.get("relation_to_plan") == "REPLACED" and u["strategy_outcome"]["actual_strategy"] == "DIRECT" for u in doc_units)
        )
        inconsistent = False
        if returned and not any(s != "DIRECT" for s in strats):
            first_ret = next(
                i for i, u in enumerate(l_units)
                if has_strat(u) and (
                    u["strategy_outcome"].get("returned_to_direct") is True
                    or (u.get("relation_to_plan") == "REPLACED" and u["strategy_outcome"]["actual_strategy"] == "DIRECT")
                )
            )
            if cov_complete or all(has_strat(u) for u in l_units[:first_ret]):
                inconsistent = True
        if any_discarded := any(
            u["strategy_outcome"]["actual_strategy"] == "DELEGATE"
            and (u["strategy_outcome"].get("result_usability") == "unusable" or (u.get("superseded") and (u.get("actual_units") or {}).get("delivered_units") in (0, None)))
            for u in doc_units
        ):
            planned_lu = (st.get("planned_units") or {}).get("logical_units")
            full_rep = any(
                u.get("relation_to_plan") in {"REPLACED", "REWORK"}
                and u["strategy_outcome"]["actual_strategy"] != "DELEGATE"
                and (u.get("actual_units") or {}).get("reused_units") in (0, None)
                and (planned_lu is None or ((u.get("actual_units") or {}).get("delivered_units") or 0) >= planned_lu)
                for u in doc_units
            )
            scopes = {u["strategy_outcome"].get("rework_scope") for u in doc_units if u["strategy_outcome"].get("rework_scope")}
            if full_rep and ((scopes <= {"partial", "none"} and scopes) or any(u["strategy_outcome"].get("rework_performed") is False for u in doc_units)):
                inconsistent = True

        # Active primary logical units ratio (unless shared/non-primary missing)
        has_shared = any(u.get("relation_to_plan") == "N:1_merged" for u in l_units)
        missing_non_primary = any((u.get("superseded") is True or u.get("relation_to_plan") == "REWORK") and not has_strat(u) for u in l_units)
        active = [u for u in l_units if not u.get("superseded") and u.get("relation_to_plan") != "REWORK"]
        if has_shared or missing_non_primary or not active:
            ratio = None
        else:
            known = sum(u["actual_units"]["logical_units"] for u in active if has_strat(u))
            total = sum(u["actual_units"]["logical_units"] for u in active)
            ratio = f"{known}/{total}"

        prim_units = [u for u in l_units if u.get("relation_to_plan") != "REWORK"]
        last_pert = prim_units[-1] if prim_units else (l_units[-1] if l_units else None)
        tail_u = l_units[-1] if l_units else None
        if last_pert and has_strat(last_pert) and (tail_u is None or has_strat(tail_u)):
            final_strat = last_pert["strategy_outcome"]["actual_strategy"]
        else:
            final_strat = None

        delegation_attempted = "DELEGATE" in strats
        abandoned = bool(planned_strat == "DELEGATE" and not delegation_attempted and cov_complete)

        if inconsistent:
            lot_status = "INCONSISTENT"
            any_lot_inconsistent = True
            all_lots_verified = False
        elif not cov_complete or total_exec == 0:
            lot_status = "PARTIAL"
            all_lots_verified = False
        elif has_shared:
            # Shared merged unit cannot attribute logical ratio cleanly to single lot -> limit -> PARTIAL at lot ratio unless run deduplicates, wait check!
            lot_status = "PARTIAL"
            all_lots_verified = False
        else:
            lot_status = "VERIFIED"

        lot_expectations[sid] = {
            "cov_complete": cov_complete,
            "total_executions": total_exec,
            "documented_executions": doc_exec,
            "missing_executions": missing_exec,
            "ratio": ratio,
            "final_strategy": final_strat,
            "delegation_attempted": delegation_attempted,
            "abandoned": abandoned,
            "lot_status": lot_status,
            "inconsistent": inconsistent,
        }

    # Run-level deduplicated coverage
    seen_eids = set()
    dedup_units = []
    for u in units:
        eid = u["exec_id"]
        if eid not in seen_eids:
            seen_eids.add(eid)
            dedup_units.append(u)
    run_cov_complete = bool(dedup_units) and all(has_strat(u) for u in dedup_units)
    if any_lot_inconsistent:
        run_strat_status = "INCONSISTENT"
    elif all_lots_verified and run_cov_complete:
        run_strat_status = "VERIFIED"
    elif units:
        run_strat_status = "PARTIAL"
    else:
        run_strat_status = "UNVERIFIED"

    return {
        "lots": lot_expectations,
        "run_strat_status": run_strat_status,
        "run_cov_complete": run_cov_complete,
        "abandoned_sum": sum(1 for le in lot_expectations.values() if le["abandoned"]),
        "attempted_sum": sum(1 for le in lot_expectations.values() if le["delegation_attempted"]),
    }


def _assert_matches_oracle(
    rec: Dict[str, Any],
    exe: Dict[str, Any],
    *,
    expect_quant: Optional[str] = "VERIFIED",
) -> Tuple[bool, str, Dict[str, Any]]:
    oracle = _independent_oracle(rec, exe)
    res = reconcile_run_plan_and_execution(
        rec, exe,
        rec_events_meta=[{"event_id": "01JZZZZ000000000000BF00001", "occurred_at": TS0, "payload": rec}],
        first_exec_occurred_at=TS1,
    )
    sr = res["strategy_reconciliation"]
    if expect_quant is not None and res["quantitative_verification"] != expect_quant:
        return False, f"quant={res['quantitative_verification']} != {expect_quant}", res
    if sr["strategy_verification_status"] != oracle["run_strat_status"]:
        return False, f"run_strat={sr['strategy_verification_status']} != {oracle['run_strat_status']} ({sr['strategy_verification_limits']})", res
    if res["status"] != oracle["run_strat_status"]:
        return False, f"overall={res['status']} != {oracle['run_strat_status']}", res
    if sr["summary"]["abandoned_planned_delegations_count"] != oracle["abandoned_sum"]:
        return False, f"abandoned={sr['summary']['abandoned_planned_delegations_count']} != {oracle['abandoned_sum']}", res
    if sr["summary"]["attempted_delegations_count"] != oracle["attempted_sum"]:
        return False, f"attempted={sr['summary']['attempted_delegations_count']} != {oracle['attempted_sum']}", res
    for lr in sr["lot_reconciliation"]:
        sid = lr["step_id"]
        exp = oracle["lots"][sid]
        cov = lr["strategy_coverage"]
        checks = [
            (cov["coverage_complete"] == exp["cov_complete"], f"{sid}.cov_complete"),
            (cov["total_executions"] == exp["total_executions"], f"{sid}.total_exec"),
            (cov["documented_executions"] == exp["documented_executions"], f"{sid}.doc_exec"),
            (cov["missing_executions"] == exp["missing_executions"], f"{sid}.missing_exec"),
            (cov["ratio"] == exp["ratio"], f"{sid}.ratio {cov['ratio']}!={exp['ratio']}"),
            (lr["final_strategy"] == exp["final_strategy"], f"{sid}.final {lr['final_strategy']}!={exp['final_strategy']}"),
            (lr["delegation_attempted"] == exp["delegation_attempted"], f"{sid}.del_att"),
            (lr["lot_strategy_verification_status"] == exp["lot_status"], f"{sid}.lot_status {lr['lot_strategy_verification_status']}!={exp['lot_status']}"),
        ]
        for cond, label in checks:
            if not cond:
                return False, f"mismatch {label}", res
    return True, "ok", res


def _run_cli(args: List[str], *, env: Dict[str, str], check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(CLI + args, env=env, capture_output=True, text=True, check=check)


def run_all_checks() -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []

    # -------------------------------------------------------------------------
    # 1. Minimum review regressions & reversed order & delegation + missing
    # -------------------------------------------------------------------------
    rec_2040, exe_e1_known = _make_run(
        [("S_LOT", "DELEGATE", 40)],
        [
            _unit("E1", ["S_LOT"], "1:N_split", 20, strategy="DIRECT"),
            _unit("E2", ["S_LOT"], "1:N_split", 20, strategy=None),
        ],
    )
    ok_1, msg_1, res_1 = _assert_matches_oracle(rec_2040, exe_e1_known)
    sr_1 = res_1["strategy_reconciliation"]
    lot_1 = sr_1["lot_reconciliation"][0]
    record(
        results, "BF_01_REVIEW_20_40_E1_DIRECT_E2_MISSING",
        ok_1
        and res_1["quantitative_verification"] == "VERIFIED"
        and res_1["status"] == "PARTIAL"
        and sr_1["strategy_verification_status"] == "PARTIAL"
        and lot_1["strategy_coverage"]["ratio"] == "20/40"
        and lot_1["final_strategy"] is None
        and lot_1["delegation_outcome_class"] == "PLANNED_EXECUTION_INCOMPLETE"
        and sr_1["summary"]["abandoned_planned_delegations_count"] == 0,
        f"{msg_1}; ratio={lot_1['strategy_coverage']['ratio']} status={res_1['status']}",
    )

    _, exe_e1_missing = _make_run(
        [("S_LOT", "DELEGATE", 40)],
        [
            _unit("E1", ["S_LOT"], "1:N_split", 20, strategy=None),
            _unit("E2", ["S_LOT"], "1:N_split", 20, strategy="DIRECT"),
        ],
    )
    ok_2, msg_2, res_2 = _assert_matches_oracle(rec_2040, exe_e1_missing)
    sr_2 = res_2["strategy_reconciliation"]
    lot_2 = sr_2["lot_reconciliation"][0]
    record(
        results, "BF_02_REVIEW_20_40_REVERSED_ORDER_STILL_PARTIAL",
        ok_2
        and res_2["quantitative_verification"] == "VERIFIED"
        and res_2["status"] == "PARTIAL"
        and sr_2["strategy_verification_status"] == "PARTIAL"
        and lot_2["strategy_coverage"]["ratio"] == "20/40"
        and lot_2["final_strategy"] == "DIRECT"
        and lot_2["delegation_outcome_class"] == "PLANNED_EXECUTION_INCOMPLETE"
        and sr_2["summary"]["abandoned_planned_delegations_count"] == 0,
        f"{msg_2}; ratio={lot_2['strategy_coverage']['ratio']} final={lot_2['final_strategy']}",
    )

    # Delegation documented on one half + unknown other half (both orders)
    _, exe_del_half1 = _make_run(
        [("S_LOT", "DELEGATE", 40)],
        [
            _unit("E1", ["S_LOT"], "1:N_split", 20, strategy="DELEGATE"),
            _unit("E2", ["S_LOT"], "1:N_split", 20, strategy=None),
        ],
    )
    ok_3a, msg_3a, res_3a = _assert_matches_oracle(rec_2040, exe_del_half1)
    _, exe_del_half2 = _make_run(
        [("S_LOT", "DELEGATE", 40)],
        [
            _unit("E1", ["S_LOT"], "1:N_split", 20, strategy=None),
            _unit("E2", ["S_LOT"], "1:N_split", 20, strategy="DELEGATE"),
        ],
    )
    ok_3b, msg_3b, res_3b = _assert_matches_oracle(rec_2040, exe_del_half2)
    lot_3a = res_3a["strategy_reconciliation"]["lot_reconciliation"][0]
    lot_3b = res_3b["strategy_reconciliation"]["lot_reconciliation"][0]
    record(
        results, "BF_03_DELEGATION_ATTEMPTED_VISIBLE_WITH_UNKNOWN_HALF_BOTH_ORDERS",
        ok_3a and ok_3b
        and lot_3a["delegation_attempted"] is True and lot_3b["delegation_attempted"] is True
        and lot_3a["delegation_outcome_class"] == "ATTEMPTED_TRACE_INCOMPLETE"
        and lot_3b["delegation_outcome_class"] == "ATTEMPTED_TRACE_INCOMPLETE"
        and lot_3a["final_strategy"] is None and lot_3b["final_strategy"] == "DELEGATE"
        and res_3a["status"] == "PARTIAL" and res_3b["status"] == "PARTIAL",
        f"a={msg_3a} b={msg_3b}",
    )

    # Multi-lot propagation: Lot 1 complete + Lot 2 20/40 partial -> Run PARTIAL
    rec_multi, exe_multi = _make_run(
        [("S1", "DIRECT", 30), ("S2", "DELEGATE", 40)],
        [
            _unit("E_S1", ["S1"], "1:1", 30, strategy="DIRECT"),
            _unit("E_S2_A", ["S2"], "1:N_split", 20, strategy="DIRECT"),
            _unit("E_S2_B", ["S2"], "1:N_split", 20, strategy=None),
        ],
    )
    ok_4, msg_4, res_4 = _assert_matches_oracle(rec_multi, exe_multi)
    record(
        results, "BF_04_MULTILOT_PARTIAL_PROPAGATES_TO_RUN",
        ok_4
        and res_4["quantitative_verification"] == "VERIFIED"
        and res_4["strategy_reconciliation"]["strategy_verification_status"] == "PARTIAL"
        and res_4["status"] == "PARTIAL"
        and res_4["strategy_reconciliation"]["lot_reconciliation"][0]["lot_strategy_verification_status"] == "VERIFIED"
        and res_4["strategy_reconciliation"]["lot_reconciliation"][1]["lot_strategy_verification_status"] == "PARTIAL",
        msg_4,
    )

    # -------------------------------------------------------------------------
    # 2. Full positive controls (proving implementation does NOT always return PARTIAL)
    # -------------------------------------------------------------------------
    pos_cases = [
        ("POS_2xDIRECT", [("S_LOT", "DELEGATE", 40)], [_unit("E1", ["S_LOT"], "1:N_split", 20, strategy="DIRECT"), _unit("E2", ["S_LOT"], "1:N_split", 20, strategy="DIRECT")]),
        ("POS_2xDELEGATE", [("S_LOT", "DELEGATE", 40)], [_unit("E1", ["S_LOT"], "1:N_split", 20, strategy="DELEGATE"), _unit("E2", ["S_LOT"], "1:N_split", 20, strategy="DELEGATE")]),
        ("POS_MIXED_COMPLETE", [("S_LOT", "DELEGATE", 40)], [_unit("E1", ["S_LOT"], "1:N_split", 20, strategy="DELEGATE"), _unit("E2", ["S_LOT"], "1:N_split", 20, strategy="DIRECT", returned_to_direct=True)]),
        ("POS_MULTILOT_COMPLETE", [("S1", "DIRECT", 30), ("S2", "DELEGATE", 40)], [_unit("E1", ["S1"], "1:1", 30, strategy="DIRECT"), _unit("E2a", ["S2"], "1:N_split", 20, strategy="DELEGATE"), _unit("E2b", ["S2"], "1:N_split", 20, strategy="DELEGATE")]),
        ("POS_DETERMINISTIC", [("S_DET", "DETERMINISTIC", 90)], [_unit("E_DET", ["S_DET"], "1:1", 90, strategy="DETERMINISTIC")]),
    ]
    pos_ok = True
    pos_err = ""
    for cname, st_def, un_def in pos_cases:
        rc, ex = _make_run(st_def, un_def)
        ok_p, msg_p, res_p = _assert_matches_oracle(rc, ex)
        if not ok_p or res_p["status"] != "VERIFIED" or res_p["strategy_reconciliation"]["strategy_verification_status"] != "VERIFIED":
            pos_ok = False
            pos_err = f"{cname}: ok={ok_p} msg={msg_p} status={res_p['status']}"
            break
    record(results, "BF_05_FULL_POSITIVE_CONTROLS_VERIFIED", pos_ok, pos_err or f"{len(pos_cases)} controls VERIFIED")

    # -------------------------------------------------------------------------
    # 3. Exhaustive combinatorial mask sweep & monotonicity checks
    # -------------------------------------------------------------------------
    combo_total = 0
    combo_failures: List[str] = []
    monotonic_checks = 0
    monotonic_failures: List[str] = []

    # Family A: N=2 exhaustive 2^2=4 masks x 6 strategy/plan patterns = 24 cases
    patterns_n2 = [
        ("DELEGATE", ("DIRECT", "DIRECT"), (20, 20)),
        ("DELEGATE", ("DELEGATE", "DELEGATE"), (20, 20)),
        ("DELEGATE", ("DELEGATE", "DIRECT"), (15, 25)),
        ("DIRECT", ("DIRECT", "DETERMINISTIC"), (10, 30)),
        ("DETERMINISTIC", ("DETERMINISTIC", "DIRECT"), (35, 5)),
        ("DELEGATE", ("DETERMINISTIC", "DELEGATE"), (20, 20)),
    ]
    for pstrat, s_pair, q_pair in patterns_n2:
        full_rec, full_exe = _make_run(
            [("S_LOT", pstrat, sum(q_pair))],
            [_unit("E1", ["S_LOT"], "1:N_split", q_pair[0], strategy=s_pair[0]),
             _unit("E2", ["S_LOT"], "1:N_split", q_pair[1], strategy=s_pair[1])],
        )
        full_res = reconcile_run_plan_and_execution(full_rec, full_exe)
        for mask in itertools.product((True, False), repeat=2):
            combo_total += 1
            units = [
                _unit(f"E{i+1}", ["S_LOT"], "1:N_split", q_pair[i], strategy=(s_pair[i] if mask[i] else None))
                for i in range(2)
            ]
            rc, ex = _make_run([("S_LOT", pstrat, sum(q_pair))], units)
            ok_c, msg_c, res_c = _assert_matches_oracle(rc, ex)
            if not ok_c:
                combo_failures.append(f"N2/{pstrat}/{s_pair}/{mask}: {msg_c}")
            # Monotonicity: any mask with False cannot keep VERIFIED or higher known units than full
            if not all(mask):
                monotonic_checks += 1
                if res_c["strategy_reconciliation"]["strategy_verification_status"] == "VERIFIED":
                    monotonic_failures.append(f"N2/{mask} remained VERIFIED")
                full_known = full_res["strategy_reconciliation"]["lot_reconciliation"][0]["strategy_coverage"]["known_logical_units"]
                sub_known = res_c["strategy_reconciliation"]["lot_reconciliation"][0]["strategy_coverage"]["known_logical_units"]
                if sub_known > full_known:
                    monotonic_failures.append(f"N2/{mask} known_units increased {sub_known}>{full_known}")

    # Family B: N=3 exhaustive 2^3=8 masks x 4 patterns = 32 cases
    patterns_n3 = [
        ("DELEGATE", ("DELEGATE", "DELEGATE", "DIRECT"), (10, 15, 25)),
        ("DELEGATE", ("DIRECT", "DIRECT", "DIRECT"), (20, 10, 10)),
        ("DIRECT", ("DIRECT", "DETERMINISTIC", "DIRECT"), (5, 30, 5)),
        ("DELEGATE", ("DELEGATE", "DETERMINISTIC", "DELEGATE"), (12, 18, 10)),
    ]
    for pstrat, s_tup, q_tup in patterns_n3:
        for mask in itertools.product((True, False), repeat=3):
            combo_total += 1
            units = [
                _unit(f"E{i+1}", ["S_LOT"], "1:N_split", q_tup[i], strategy=(s_tup[i] if mask[i] else None))
                for i in range(3)
            ]
            rc, ex = _make_run([("S_LOT", pstrat, sum(q_tup))], units)
            ok_c, msg_c, res_c = _assert_matches_oracle(rc, ex)
            if not ok_c:
                combo_failures.append(f"N3/{pstrat}/{s_tup}/{mask}: {msg_c}")
            if not all(mask):
                monotonic_checks += 1
                if res_c["strategy_reconciliation"]["strategy_verification_status"] == "VERIFIED":
                    monotonic_failures.append(f"N3/{mask} remained VERIFIED")

    # Family C: N=4 exhaustive 2^4=16 masks x 3 patterns = 48 cases
    patterns_n4 = [
        ("DELEGATE", ("DELEGATE", "DELEGATE", "DIRECT", "DIRECT"), (10, 10, 10, 10)),
        ("DELEGATE", ("DIRECT", "DELEGATE", "DETERMINISTIC", "DIRECT"), (5, 15, 10, 10)),
        ("DETERMINISTIC", ("DETERMINISTIC", "DETERMINISTIC", "DIRECT", "DETERMINISTIC"), (25, 25, 20, 20)),
    ]
    for pstrat, s_tup, q_tup in patterns_n4:
        for mask in itertools.product((True, False), repeat=4):
            combo_total += 1
            units = [
                _unit(f"E{i+1}", ["S_LOT"], "1:N_split", q_tup[i], strategy=(s_tup[i] if mask[i] else None))
                for i in range(4)
            ]
            rc, ex = _make_run([("S_LOT", pstrat, sum(q_tup))], units)
            ok_c, msg_c, res_c = _assert_matches_oracle(rc, ex)
            if not ok_c:
                combo_failures.append(f"N4/{pstrat}/{mask}: {msg_c}")
            if not all(mask):
                monotonic_checks += 1
                if res_c["strategy_reconciliation"]["strategy_verification_status"] == "VERIFIED":
                    monotonic_failures.append(f"N4/{mask} remained VERIFIED")

    # Family D: Multi-lot 2 lots (all 4x4=16 state combinations across split S1 & split S2)
    for m1 in itertools.product((True, False), repeat=2):
        for m2 in itertools.product((True, False), repeat=2):
            combo_total += 1
            units = [
                _unit("E1A", ["S1"], "1:N_split", 20, strategy=("DIRECT" if m1[0] else None)),
                _unit("E1B", ["S1"], "1:N_split", 20, strategy=("DELEGATE" if m1[1] else None)),
                _unit("E2A", ["S2"], "1:N_split", 15, strategy=("DETERMINISTIC" if m2[0] else None)),
                _unit("E2B", ["S2"], "1:N_split", 25, strategy=("DIRECT" if m2[1] else None)),
            ]
            rc, ex = _make_run([("S1", "DELEGATE", 40), ("S2", "DETERMINISTIC", 40)], units)
            ok_c, msg_c, res_c = _assert_matches_oracle(rc, ex)
            if not ok_c:
                combo_failures.append(f"M2/{m1}/{m2}: {msg_c}")
            if not (all(m1) and all(m2)):
                monotonic_checks += 1
                if res_c["strategy_reconciliation"]["strategy_verification_status"] == "VERIFIED":
                    monotonic_failures.append(f"M2/{m1}/{m2} remained VERIFIED")

    # Family E: Multi-lot 3 lots (all 8 lot-completeness patterns: complete vs 1-missing per lot)
    for l_comp in itertools.product((True, False), repeat=3):
        combo_total += 1
        units = []
        for idx, is_c in enumerate(l_comp, 1):
            sid = f"S{idx}"
            units.append(_unit(f"E{idx}_1", [sid], "1:N_split", 10, strategy="DELEGATE"))
            units.append(_unit(f"E{idx}_2", [sid], "1:N_split", 10, strategy=("DELEGATE" if is_c else None)))
        rc, ex = _make_run([("S1", "DELEGATE", 20), ("S2", "DELEGATE", 20), ("S3", "DELEGATE", 20)], units)
        ok_c, msg_c, res_c = _assert_matches_oracle(rc, ex)
        if not ok_c:
            combo_failures.append(f"M3/{l_comp}: {msg_c}")
        if not all(l_comp):
            monotonic_checks += 1
            if res_c["strategy_reconciliation"]["strategy_verification_status"] == "VERIFIED":
                monotonic_failures.append(f"M3/{l_comp} remained VERIFIED")

    # Family F: N:1_merged (4 masks across merged unit + independent lot S3, verifying zero double-counting)
    for has_merged_so in (True, False):
        for has_s3_so in (True, False):
            combo_total += 1
            u_m = _unit("E_MERGED", ["S1", "S2"], "N:1_merged", 30, strategy=("DETERMINISTIC" if has_merged_so else None))
            u_3 = _unit("E_S3", ["S3"], "1:1", 20, strategy=("DIRECT" if has_s3_so else None))
            rc, ex = _make_run([("S1", "DIRECT", 15), ("S2", "DIRECT", 15), ("S3", "DIRECT", 20)], [u_m, u_3], total_den=50)
            res_m = reconcile_run_plan_and_execution(rc, ex)
            sr_m = res_m["strategy_reconciliation"]
            rcov = sr_m["strategy_coverage"]
            expected_known = (30 if has_merged_so else 0) + (20 if has_s3_so else 0)
            if rcov["total_executions"] != 2 or rcov["total_logical_units"] != 50 or rcov["known_logical_units"] != expected_known:
                combo_failures.append(f"MERGED/{has_merged_so}/{has_s3_so}: run_cov={rcov}")
            # Because N:1_merged is shared across S1/S2, lot-level quantity_limit is recorded (no double count!)
            lot_s1 = sr_m["lot_reconciliation"][0]
            if lot_s1["strategy_coverage"]["quantity_reconstructible"] is not False:
                combo_failures.append(f"MERGED S1 should flag non-attributable quantity: {lot_s1['strategy_coverage']}")

    # Family G: Superseded + REPLACED (all 2^2=4 masks) & primary + REWORK (all 2^2=4 masks)
    for mask in itertools.product((True, False), repeat=2):
        # G1: Superseded DELEGATE (unusable, 0 deliv) + REPLACED DIRECT (40 deliv)
        combo_total += 1
        u_sup = _unit("E_SUP", ["S_LOT"], "1:1", 40, delivered=0, superseded=True, strategy=("DELEGATE" if mask[0] else None), usability="unusable", rework_performed=True, rework_scope="full")
        u_rep = _unit("E_REP", ["S_LOT"], "REPLACED", 40, delivered=40, strategy=("DIRECT" if mask[1] else None), rework_performed=True, rework_scope="full", returned_to_direct=True)
        rc, ex = _make_run([("S_LOT", "DELEGATE", 40)], [u_sup, u_rep])
        ok_g1, msg_g1, _ = _assert_matches_oracle(rc, ex)
        if not ok_g1:
            combo_failures.append(f"REPLACED/{mask}: {msg_g1}")

        # G2: Primary DELEGATE (partial, 40 deliv) + REWORK DIRECT (10 deliv)
        combo_total += 1
        u_pr = _unit("E_PR", ["S_LOT"], "1:1", 40, delivered=40, strategy=("DELEGATE" if mask[0] else None), usability="partial")
        u_rw = _unit("E_RW", ["S_LOT"], "REWORK", 10, delivered=10, strategy=("DIRECT" if mask[1] else None), rework_performed=True, rework_scope="partial", returned_to_direct=True)
        rc2, ex2 = _make_run([("S_LOT", "DELEGATE", 40)], [u_pr, u_rw])
        ok_g2, msg_g2, _ = _assert_matches_oracle(rc2, ex2)
        if not ok_g2:
            combo_failures.append(f"REWORK/{mask}: {msg_g2}")

    record(
        results, "BF_06_EXHAUSTIVE_COMBINATORIAL_COVERAGE_SWEEP",
        len(combo_failures) == 0 and combo_total >= 136,
        f"tested={combo_total} failures={combo_failures[:3]}",
    )
    record(
        results, "BF_07_MONOTONICITY_REMOVING_EVIDENCE_NEVER_INCREASES_CERTAINTY",
        len(monotonic_failures) == 0 and monotonic_checks >= 100,
        f"checked={monotonic_checks} failures={monotonic_failures[:3]}",
    )

    # -------------------------------------------------------------------------
    # 4. Contradiction alongside missing data stays INCONSISTENT (never PARTIAL)
    # -------------------------------------------------------------------------
    # Case A: Lot 1 contradicts (discarded delegation marked partial) while Lot 2 is 20/40 missing
    rec_inc, exe_inc = _make_run(
        [("S1", "DELEGATE", 40), ("S2", "DELEGATE", 40)],
        [
            _unit("E1_BAD", ["S1"], "1:1", 40, delivered=0, superseded=True, strategy="DELEGATE", usability="unusable", rework_performed=True, rework_scope="partial"),
            _unit("E1_REP", ["S1"], "REPLACED", 40, delivered=40, strategy="DIRECT", rework_performed=True, rework_scope="partial", returned_to_direct=True),
            _unit("E2_A", ["S2"], "1:N_split", 20, strategy="DIRECT"),
            _unit("E2_B", ["S2"], "1:N_split", 20, strategy=None),
        ],
    )
    ok_inc, msg_inc, res_inc = _assert_matches_oracle(rec_inc, exe_inc)
    # Case B: Single lot where E1 claims returned_to_direct without delegation while E2 lacks strategy_outcome
    rec_inc2, exe_inc2 = _make_run(
        [("S1", "DELEGATE", 40)],
        [
            _unit("E1_RET", ["S1"], "1:N_split", 20, strategy="DIRECT", returned_to_direct=True),
            _unit("E2_MIS", ["S1"], "1:N_split", 20, strategy=None),
        ],
    )
    ok_inc2, msg_inc2, res_inc2 = _assert_matches_oracle(rec_inc2, exe_inc2)
    record(
        results, "BF_08_CONTRADICTION_WITH_MISSING_DATA_STAYS_INCONSISTENT",
        ok_inc and ok_inc2
        and res_inc["status"] == "INCONSISTENT"
        and res_inc["strategy_reconciliation"]["strategy_verification_status"] == "INCONSISTENT"
        and res_inc2["status"] == "INCONSISTENT"
        and res_inc2["strategy_reconciliation"]["strategy_verification_status"] == "INCONSISTENT",
        f"inc1={msg_inc} ({res_inc['status']}) inc2={msg_inc2} ({res_inc2['status']})",
    )

    # -------------------------------------------------------------------------
    # 5. Legacy readability & lightweight DIRECT TASK exemption
    # -------------------------------------------------------------------------
    rec_legacy = {"plan_id": "P_LEG", "reconciliation_level": "STEP_RECONCILED", "planned_steps": [{"step_id": "S1", "planned_units": {"logical_units": 10, "batches": 1}}]}
    exe_legacy = {"reconciles_plan_id": "P_LEG", "reconciliation_level": "STEP_RECONCILED", "executed_units": [{"exec_id": "E1", "linked_step_ids": ["S1"], "relation_to_plan": "1:1", "actual_units": {"logical_units": 10, "batches_executed": 1, "delivered_units": 10}}], "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "10/10", "execution_status": "COMPLETED"}}
    r_leg = reconcile_run_plan_and_execution(rec_legacy, exe_legacy)
    exe_light = {"reconciliation_level": "SUMMARY", "verification_results": {"process_executed": True, "output_produced": True, "execution_status": "COMPLETED"}}
    r_light = reconcile_run_plan_and_execution({}, exe_light)
    record(
        results, "BF_09_LEGACY_AND_LIGHTWEIGHT_DIRECT_TASK_PRESERVED",
        r_leg["status"] == "VERIFIED" and "strategy_reconciliation" not in r_leg
        and r_light["status"] == "SUMMARY_VERIFIED" and "strategy_reconciliation" not in r_light,
        f"leg={r_leg['status']} light={r_light['status']}",
    )

    # -------------------------------------------------------------------------
    # 6. Full projection parity: direct, SQLite, ReadOnlyVaultReader, CLI, compact,
    #    rebuild_cache, and 0.15 -> 0.16 stale cache rebuild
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
            r_id = v.start_run(project_id="BF_PARITY", task_family="block_b_final_test", description="20/40 parity")["run_id"]
            v.write_event("run.recommended", run_id=r_id, occurred_at=TS0, summary="rec 40", payload=rec_2040)
            v.write_event("run.execution", run_id=r_id, occurred_at=TS1, summary="exe 20/40", payload=exe_e1_known)
            v.compact()

            q_sql = v.query_context(task_family="block_b_final_test", limit=10)
            v.rebuild_cache()
            q_reb = v.query_context(task_family="block_b_final_test", limit=10)
            ro = ReadOnlyVaultReader(vault_root=base / "vault", device_id="SYNTH-PC", environment_id="antigravity-cli", isolated_root=base)
            q_ro = ro.query_context(task_family="block_b_final_test", limit=10)
            ro_idx = ReadOnlyVaultReader(vault_root=base / "vault", device_id="SYNTH-PC", environment_id="antigravity-cli", index_only=True, isolated_root=base)
            q_idx = ro_idx.query_context(task_family="block_b_final_test", limit=10)
            p_cli = _run_cli(["--read-only", "query-context", "--task-family", "block_b_final_test", "--limit", "10"], env=env_cli)
            q_cli = json.loads(p_cli.stdout)

            sr_sql = q_sql["relevant_runs"][0]["strategy_reconciliation"]
            sr_reb = q_reb["relevant_runs"][0]["strategy_reconciliation"]
            sr_ro = q_ro["relevant_runs"][0]["strategy_reconciliation"]
            sr_idx = q_idx["relevant_runs"][0]["strategy_reconciliation"]
            sr_cli = q_cli["relevant_runs"][0]["strategy_reconciliation"]
            direct_rec = res_1["strategy_reconciliation"]
            record(
                results, "BF_10_PARITY_DIRECT_SQLITE_RO_CLI_COMPACT_REBUILD",
                sr_sql == sr_reb == sr_ro == sr_idx == sr_cli == direct_rec
                and sr_sql["strategy_verification_status"] == "PARTIAL"
                and sr_sql["strategy_coverage"]["ratio"] == "20/40",
                f"status={sr_sql['strategy_verification_status']} cov={sr_sql['strategy_coverage']}",
            )
        finally:
            v.close()

        # Simulate stale 0.15 cache with old false-VERIFIED status and verify auto-rebuild to 0.16 fixes it
        conn_15 = sqlite3.connect(str(cfg.cache_db))
        conn_15.execute("UPDATE meta SET value='0.15' WHERE key='cache_schema'")
        conn_15.commit()
        conn_15.close()
        v2 = AWAVault(cfg)
        try:
            ver_rebuilt = v2.conn.execute("SELECT value FROM meta WHERE key='cache_schema'").fetchone()[0]
            q_auto = v2.query_context(task_family="block_b_final_test", limit=10)
            sr_auto = q_auto["relevant_runs"][0]["strategy_reconciliation"]
            record(
                results, "BF_11_CACHE_015_TO_016_AUTO_REBUILD",
                CACHE_VERSION == "0.16"
                and ver_rebuilt == "0.16"
                and sr_auto["strategy_verification_status"] == "PARTIAL"
                and sr_auto["strategy_coverage"]["ratio"] == "20/40",
                f"CACHE_VERSION={CACHE_VERSION} rebuilt={ver_rebuilt}",
            )
        finally:
            v2.close()

    # Mixed complete sequence vs incomplete sequence & BLOCKED unit mask
    rc_mix, ex_mix = _make_run(
        [("S_LOT", "DELEGATE", 40)],
        [
            _unit("E1", ["S_LOT"], "1:N_split", 20, strategy="DELEGATE"),
            _unit("E2", ["S_LOT"], "1:N_split", 20, strategy="DIRECT", returned_to_direct=True),
        ],
    )
    r_mix = reconcile_run_plan_and_execution(rc_mix, ex_mix)
    lot_mix = r_mix["strategy_reconciliation"]["lot_reconciliation"][0]
    rc_blk, ex_blk_full = _make_run(
        [("S_LOT", "BLOCKED", 20)],
        [
            _unit("E_BLK", ["S_LOT"], "1:N_split", 20, delivered=0, strategy="BLOCKED", usability="unusable"),
            _unit("E_REC", ["S_LOT"], "1:N_split", 20, delivered=20, strategy="DIRECT"),
        ],
        total_den=20,
    )
    _, ex_blk_part = _make_run(
        [("S_LOT", "BLOCKED", 20)],
        [
            _unit("E_BLK", ["S_LOT"], "1:N_split", 20, delivered=0, strategy=None),
            _unit("E_REC", ["S_LOT"], "1:N_split", 20, delivered=20, strategy="DIRECT"),
        ],
        total_den=20,
    )
    r_blk_full = reconcile_run_plan_and_execution(rc_blk, ex_blk_full)
    r_blk_part = reconcile_run_plan_and_execution(rc_blk, ex_blk_part)
    record(
        results, "BF_12_MIXED_COMPLETE_VS_INCOMPLETE_AND_BLOCKED_MASK",
        lot_mix["strategy_sequence_type"] == "MIXED_COMPLETE"
        and lot_mix["strategy_sequence_complete"] is True
        and res_1["strategy_reconciliation"]["lot_reconciliation"][0]["strategy_sequence_type"] == "INCOMPLETE"
        and r_blk_full["status"] == "VERIFIED"
        and r_blk_part["status"] == "PARTIAL",
        f"mix={lot_mix['strategy_sequence_type']} blk_full={r_blk_full['status']} blk_part={r_blk_part['status']}",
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
    print(f"AWA v{VERSION} RC4 Block B final exhaustive test ({len(res)}/{len(res)} checks): PASS")


if __name__ == "__main__":
    main()
