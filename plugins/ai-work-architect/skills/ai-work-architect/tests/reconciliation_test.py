#!/usr/bin/env python3
"""Deterministic reconciliation, payload-semantics, and negative-case checks for AWA 0.8.0.

Stdlib only. Exercises:
- 1:1, 1:N_split, N:1_merged, ADDED_UNPLANNED, REPLACED, REWORK, SUMMARY_UNLINKED;
- telemetry plausibility and anti-false-completion guards;
- cross-validation of planned_steps vs executed_units and removed_step_ids;
- negative/inconsistent reconciliation rejection;
- backward compatibility with legacy 0.7.1 payloads.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from awa_vault import ReadOnlyVaultReader, VERSION, reconcile_run_plan_and_execution, validate_event  # noqa: E402


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def _ev(eid: str, etype: str, rid: str | None, payload: dict) -> dict:
    return {
        "schema_version": "1.0",
        "event_id": eid,
        "occurred_at": "2026-12-14T10:00:00Z",
        "event_type": etype,
        "architect_version": VERSION,
        "environment": "codex-desktop",
        "device_id": "SYNTHETIC-PC",
        "run_id": rid,
        "project_id": "SYNTHETIC_TEST",
        "task_family": "reconciliation_test",
        "summary": "SYNTHETIC: test event",
        "payload": payload,
    }


def run_reconciliation_checks() -> None:
    rid = "R_01JZZZZ0000000000000009000"

    # 1. Explicit N:1_merged case (§6.1): 3 planned logical steps merged into 1 executed unit.
    rec_n1 = {
        "plan_id": "P_MERGE",
        "triage": "COMPOSITE_TASK",
        "reconciliation_level": "STEP_RECONCILED",
        "planned_steps": [
            {"step_id": "S01_EXTRACT_REQS", "planned_units": {"logical_units": 10, "batches": 1}},
            {"step_id": "S02_FIND_GAPS", "planned_units": {"logical_units": 10, "batches": 1}},
            {"step_id": "S03_DRAFT_EMAIL", "planned_units": {"logical_units": 10, "batches": 1}},
        ],
    }
    exe_n1 = {
        "reconciles_plan_id": "P_MERGE",
        "reconciliation_level": "STEP_RECONCILED",
        "executed_units": [
            {
                "exec_id": "E01_SHARED_CORPUS_PASS",
                "linked_step_ids": ["S01_EXTRACT_REQS", "S02_FIND_GAPS", "S03_DRAFT_EMAIL"],
                "relation_to_plan": "N:1_merged",
                "kind": "direct_interlocutor",
                "branch_id": None,
                "delegation_status": "EVALUATED_NOT_CONVENIENT",
                "actual_resource": "gpt-6.1-sol",
                "actual_units": {"logical_units": 30, "batches_executed": 1, "exceptions_observed": 0, "extra_attempts": 0, "rework_batches": 0},
                "verification_outcome": "PASS",
                "telemetry": {
                    "measurement_status": "MEASURED",
                    "input_tokens": 22000,
                    "cached_input_tokens": 12000,
                    "output_tokens": 1400,
                    "elapsed_wall_s": 24.5,
                    "monetary_cost": None,
                },
            }
        ],
        "removed_step_ids": [],
        "telemetry_raw": {
          "scope": "coordinator_plus_branches_deduplicated",
          "convention": "codex_cached_included_in_input",
          "measurement_status": "MEASURED",
          "input_tokens": 22000,
          "cached_input_tokens": 12000,
          "output_tokens": 1400,
          "elapsed_wall_s": 24.5,
          "monetary_cost": None
        },
        "verification_results": {
            "process_executed": True,
            "output_produced": True,
            "structurally_valid": True,
            "completeness_checked": True,
            "completeness_ratio": "30/30",
            "semantically_verified": True,
            "requirements_met": True,
            "user_acceptance": "UNKNOWN",
            "execution_status": "COMPLETED",
        },
    }
    check(validate_event(_ev("01JZZZZ0000000000000009001", "run.recommended", rid, rec_n1)) == [], "N:1 recommended valid")
    check(validate_event(_ev("01JZZZZ0000000000000009002", "run.execution", rid, exe_n1)) == [], "N:1 execution valid")
    recon = reconcile_run_plan_and_execution(rec_n1, exe_n1)
    check(recon["valid"] is True, f"N:1 reconcile valid: {recon}")
    s = recon["summary"]
    check(s["planned_steps_count"] == 3 and s["covered_steps_count"] == 3 and s["executed_units_count"] == 1, "N:1 step coverage")
    check(s["n1_merged_units"] == 1 and s["planned_logical_units_sum"] == 30, "N:1 logical units conserved without double counting")
    check(exe_n1["telemetry_raw"]["input_tokens"] == exe_n1["executed_units"][0]["telemetry"]["input_tokens"], "no double counting in telemetry")

    # 2. SUMMARY_UNLINKED without a plan (§6.2).
    exe_summary = {
        "reconciles_plan_id": None,
        "reconciliation_level": "SUMMARY",
        "executed_units": [
            {
                "exec_id": "E01_DIRECT",
                "linked_step_ids": [],
                "relation_to_plan": "SUMMARY_UNLINKED",
                "kind": "direct_interlocutor",
                "actual_units": {"logical_units": 1, "batches_executed": 1},
                "verification_outcome": "PASS",
            }
        ],
        "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "1/1", "execution_status": "COMPLETED"},
    }
    check(validate_event(_ev("01JZZZZ0000000000000009003", "run.execution", rid, exe_summary)) == [], "SUMMARY_UNLINKED valid")
    check(reconcile_run_plan_and_execution(None, exe_summary)["valid"] is True, "SUMMARY reconcile valid")

    # 3. STEP_RECONCILED with 1:1, 1:N_split, REWORK, ADDED_UNPLANNED, REPLACED, removed_step_ids.
    rec_mix = {
        "plan_id": "P_MIX",
        "reconciliation_level": "STEP_RECONCILED",
        "planned_steps": [
            {"step_id": "S1", "planned_units": {"logical_units": 100}},
            {"step_id": "S2", "planned_units": {"logical_units": 20}},
            {"step_id": "S3_OPTIONAL", "planned_units": {"logical_units": 5}},
        ],
    }
    exe_mix = {
        "reconciles_plan_id": "P_MIX",
        "reconciliation_level": "STEP_RECONCILED",
        "executed_units": [
            {"exec_id": "E1", "linked_step_ids": ["S1"], "relation_to_plan": "1:N_split", "kind": "subagent"},
            {"exec_id": "E2_REWORK", "linked_step_ids": ["S1"], "relation_to_plan": "REWORK", "kind": "subagent"},
            {"exec_id": "E3_REP", "linked_step_ids": ["S2"], "relation_to_plan": "REPLACED", "kind": "direct_interlocutor"},
            {"exec_id": "E4_EXTRA", "linked_step_ids": [], "relation_to_plan": "ADDED_UNPLANNED", "kind": "deterministic_script"},
        ],
        "removed_step_ids": ["S3_OPTIONAL"],
    }
    check(validate_event(_ev("01JZZZZ0000000000000009004", "run.execution", rid, exe_mix)) == [], "mixed relations valid")
    rmix = reconcile_run_plan_and_execution(rec_mix, exe_mix)
    check(rmix["valid"] is True and rmix["summary"]["rework_units"] == 1 and rmix["summary"]["unplanned_additions"] == 1 and rmix["summary"]["removed_steps_count"] == 1,
          f"mixed reconcile summary: {rmix}")

    # 4. Negative cases (§6.1, §6.2, telemetry & anti-false-completion).
    # 4a. Ambiguity §6.2: 1:1 with empty linked_step_ids and no plan must fail.
    bad_summary = {
        "reconciles_plan_id": None,
        "reconciliation_level": "SUMMARY",
        "executed_units": [{"exec_id": "E1", "linked_step_ids": [], "relation_to_plan": "1:1"}],
    }
    check(validate_event(_ev("01JZZZZ0000000000000009010", "run.execution", rid, bad_summary)) != [], "reject 1:1 without plan")

    # 4b. N:1_merged with fewer than 2 distinct steps must fail.
    bad_n1 = {
        "reconciles_plan_id": "P1",
        "reconciliation_level": "STEP_RECONCILED",
        "executed_units": [{"exec_id": "E1", "linked_step_ids": ["S1"], "relation_to_plan": "N:1_merged"}],
    }
    check(validate_event(_ev("01JZZZZ0000000000000009011", "run.execution", rid, bad_n1)) != [], "reject N:1_merged with 1 step")

    # 4c. Duplicate exec_id must fail.
    bad_dup = {
        "reconciles_plan_id": "P1",
        "reconciliation_level": "STEP_RECONCILED",
        "executed_units": [
            {"exec_id": "E1", "linked_step_ids": ["S1"], "relation_to_plan": "1:1"},
            {"exec_id": "E1", "linked_step_ids": ["S2"], "relation_to_plan": "1:1"},
        ],
    }
    check(validate_event(_ev("01JZZZZ0000000000000009012", "run.execution", rid, bad_dup)) != [], "reject duplicate exec_id")

    # 4d. Cross-reconciliation mismatch: unknown step_id, uncovered step, and step both executed and removed.
    bad_cross = {
        "reconciles_plan_id": "P_MIX",
        "reconciliation_level": "STEP_RECONCILED",
        "executed_units": [
            {"exec_id": "E1", "linked_step_ids": ["S_MISSING"], "relation_to_plan": "1:1"},
            {"exec_id": "E2", "linked_step_ids": ["S3_OPTIONAL"], "relation_to_plan": "1:1"},
        ],
        "removed_step_ids": ["S3_OPTIONAL"],
    }
    rbad = reconcile_run_plan_and_execution(rec_mix, bad_cross)
    check(rbad["valid"] is False and len(rbad["errors"]) >= 3, f"inconsistent reconciliation caught: {rbad}")

    # 4e. Negative duration, cached > input (Codex convention), and 0/20 COMPLETED must fail.
    bad_tel = {"telemetry_raw": {"convention": "codex_cached_included_in_input", "input_tokens": 100, "cached_input_tokens": 200, "elapsed_wall_s": -3437.1}}
    errs_tel = validate_event(_ev("01JZZZZ0000000000000009013", "run.execution", rid, bad_tel))
    check(len(errs_tel) >= 2, f"negative duration & cached > input rejected: {errs_tel}")

    bad_comp = {"verification_results": {"completeness_ratio": "0/20", "execution_status": "COMPLETED"}}
    check(validate_event(_ev("01JZZZZ0000000000000009014", "run.execution", rid, bad_comp)) != [], "0/20 COMPLETED rejected")

    # 5. Legacy 0.7.1 events without 0.8.0 fields remain 100% valid.
    legacy = _ev("01JZZZZ0000000000000009015", "run.execution", rid, {"tool": "python", "result": "ok"})
    legacy["architect_version"] = "0.7.1"
    check(validate_event(legacy) == [], "legacy 0.7.1 run.execution remains valid")

    # 6. Criticità A (§2.3): Deduplication valid vs 0 executed vs partial/overflow ratios.
    rec_100 = {
        "plan_id": "P_DEDUP",
        "reconciliation_level": "STEP_RECONCILED",
        "planned_steps": [{"step_id": "S_CLASSIFY", "planned_units": {"logical_units": 100, "batches": 5}}],
    }
    exe_dedup_ok = {
        "reconciles_plan_id": "P_DEDUP",
        "reconciliation_level": "STEP_RECONCILED",
        "deduplication_applied": True,
        "executed_units": [
            {
                "exec_id": "E_DEDUP_BATCHES",
                "linked_step_ids": ["S_CLASSIFY"],
                "relation_to_plan": "1:1",
                "kind": "hybrid_script_plus_worker",
                "actual_units": {
                    "logical_units": 100,
                    "unique_units": 60,
                    "processed_units": 60,
                    "batches_executed": 3,
                    "delivered_units": 100,
                },
                "verification_outcome": "PASS",
            }
        ],
        "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "100/100", "execution_status": "COMPLETED"},
    }
    r_dedup = reconcile_run_plan_and_execution(rec_100, exe_dedup_ok)
    check(r_dedup["valid"] and r_dedup["status"] == "VERIFIED" and r_dedup["quantitative_verification"] == "VERIFIED",
          f"valid deduplication must pass: {r_dedup}")

    exe_zero_contradiction = {
        "reconciles_plan_id": "P_MERGE",
        "reconciliation_level": "STEP_RECONCILED",
        "executed_units": [
            {
                "exec_id": "E01_ZERO",
                "linked_step_ids": ["S01_EXTRACT_REQS", "S02_FIND_GAPS", "S03_DRAFT_EMAIL"],
                "relation_to_plan": "N:1_merged",
                "actual_units": {"logical_units": 0, "batches_executed": 0, "processed_units": 0},
            }
        ],
        "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "30/30", "execution_status": "COMPLETED"},
    }
    r_zero = reconcile_run_plan_and_execution(rec_n1, exe_zero_contradiction)
    check((not r_zero["valid"]) and r_zero["status"] == "INCONSISTENT" and r_zero["quantitative_verification"] == "INCONSISTENT",
          f"0 executed vs 30/30 COMPLETED must be rejected: {r_zero}")

    check(validate_event(_ev("01JZZZZ0000000000000009020", "run.execution", rid,
                             {"verification_results": {"completeness_ratio": "105/100", "execution_status": "COMPLETED"}})) != [],
          "ratio > denominator rejected")
    check(validate_event(_ev("01JZZZZ0000000000000009021", "run.execution", rid,
                             {"verification_results": {"completeness_ratio": "60/100", "execution_status": "COMPLETED"}})) != [],
          "partial ratio COMPLETED without authorization rejected")

    dup_claim_exe = {
        "reconciles_plan_id": "P_DEDUP",
        "reconciliation_level": "STEP_RECONCILED",
        "executed_units": [
            {"exec_id": "E1", "linked_step_ids": ["S_CLASSIFY"], "relation_to_plan": "1:1", "actual_units": {"logical_units": 100, "batches_executed": 1}},
            {"exec_id": "E2", "linked_step_ids": ["S_CLASSIFY"], "relation_to_plan": "1:1", "actual_units": {"logical_units": 100, "batches_executed": 1}},
        ],
    }
    check(not reconcile_run_plan_and_execution(rec_100, dup_claim_exe)["valid"], "duplicate 1:1 primary claim rejected")

    # 7. Criticità A (§2.4): Telemetry coherence (total < unit rejected; parallel wall-clock & coordinator overhead accepted).
    exe_bad_tel = {
        "reconciles_plan_id": "P_MERGE",
        "reconciliation_level": "STEP_RECONCILED",
        "executed_units": [
            {
                "exec_id": "E01",
                "linked_step_ids": ["S01_EXTRACT_REQS", "S02_FIND_GAPS", "S03_DRAFT_EMAIL"],
                "relation_to_plan": "N:1_merged",
                "actual_units": {"logical_units": 30, "batches_executed": 1},
                "telemetry": {"measurement_status": "MEASURED", "convention": "codex_cached_included_in_input", "input_tokens": 22000, "output_tokens": 900, "elapsed_wall_s": 24.5},
            }
        ],
        "telemetry_raw": {"scope": "coordinator_plus_branches_deduplicated", "convention": "codex_cached_included_in_input",
                          "measurement_status": "MEASURED", "input_tokens": 13000, "output_tokens": 1200, "elapsed_wall_s": 10.0},
    }
    r_bad_tel = reconcile_run_plan_and_execution(rec_n1, exe_bad_tel)
    check((not r_bad_tel["valid"]) and r_bad_tel["telemetry_verification"] == "INCONSISTENT",
          f"total < unit telemetry rejected: {r_bad_tel}")

    rec_two = {
        "plan_id": "P_PAR",
        "reconciliation_level": "STEP_RECONCILED",
        "planned_steps": [{"step_id": "S1", "planned_units": {"logical_units": 10}}, {"step_id": "S2", "planned_units": {"logical_units": 10}}],
    }
    exe_parallel_ok = {
        "reconciles_plan_id": "P_PAR",
        "reconciliation_level": "STEP_RECONCILED",
        "executed_units": [
            {"exec_id": "W1", "linked_step_ids": ["S1"], "relation_to_plan": "1:1", "actual_units": {"logical_units": 10, "batches_executed": 1},
             "telemetry": {"measurement_status": "MEASURED", "convention": "codex_cached_included_in_input", "input_tokens": 15000, "output_tokens": 500, "elapsed_wall_s": 15.0}},
            {"exec_id": "W2", "linked_step_ids": ["S2"], "relation_to_plan": "1:1", "actual_units": {"logical_units": 10, "batches_executed": 1},
             "telemetry": {"measurement_status": "MEASURED", "convention": "codex_cached_included_in_input", "input_tokens": 15000, "output_tokens": 500, "elapsed_wall_s": 18.0}},
        ],
        # Wall-clock 20.0 < sum(15+18=33) is VALID for parallel workers, and 32000 > 15000+15000 allows coordinator overhead.
        "telemetry_raw": {"scope": "coordinator_plus_branches_deduplicated", "convention": "codex_cached_included_in_input",
                          "measurement_status": "MEASURED", "input_tokens": 32000, "output_tokens": 1300, "elapsed_wall_s": 20.0},
    }
    r_par = reconcile_run_plan_and_execution(rec_two, exe_parallel_ok)
    check(r_par["valid"] and r_par["telemetry_verification"] == "VERIFIED", f"parallel wall-clock & overhead valid: {r_par}")

    exe_bad_disjoint = dict(exe_parallel_ok, telemetry_raw={
        "scope": "coordinator_plus_branches_deduplicated", "convention": "codex_cached_included_in_input",
        "measurement_status": "MEASURED", "input_tokens": 25000, "output_tokens": 1300, "elapsed_wall_s": 20.0,
    })
    check(reconcile_run_plan_and_execution(rec_two, exe_bad_disjoint)["telemetry_verification"] == "INCONSISTENT",
          "total < sum of disjoint measured units rejected")

    # 8. Criticità A (§2.5): Plan revision chains, initial-plan reconciliation after reroute, ghost plan & cycle rejection.
    rr_valid = [{"previous_plan_id": "P_PAR", "new_plan_id": "P_PAR_V2", "affected_step_ids": ["S2"],
                 "added_steps": [{"step_id": "S_ADDED", "planned_units": {"logical_units": 2}}]}]
    exe_after_rr_initial = dict(exe_parallel_ok, reconciles_plan_id="P_PAR")
    r_init = reconcile_run_plan_and_execution(rec_two, exe_after_rr_initial, rr_valid)
    check(r_init["valid"] and r_init["reconciled_against"] == "INITIAL_PLAN_AFTER_REROUTE" and r_init["plan_chain"] == ["P_PAR", "P_PAR_V2"],
          f"reconcile against initial plan after reroute: {r_init}")

    rr_ghost = [{"previous_plan_id": "P_GHOST", "new_plan_id": "P_PAR_V2", "affected_step_ids": ["S_NOPE"]}]
    r_ghost = reconcile_run_plan_and_execution(rec_two, exe_parallel_ok, rr_ghost)
    check((not r_ghost["valid"]) and len(r_ghost["errors"]) >= 2, f"ghost reroute caught: {r_ghost}")

    rr_cycle = [{"previous_plan_id": "P_PAR", "new_plan_id": "P_PAR_V2"}, {"previous_plan_id": "P_PAR_V2", "new_plan_id": "P_PAR"}]
    check(not reconcile_run_plan_and_execution(rec_two, exe_parallel_ok, rr_cycle)["valid"], "plan revision cycle rejected")


def run_cli_end_to_end_reconciliation_check() -> None:
    """Criticità A (§2.6, §2.7): verify reconciliation runs inside normal CLI lifecycle and excludes INCONSISTENT runs."""
    import os
    import subprocess
    import tempfile

    cli = [sys.executable, str(ROOT / "scripts" / "awa_cli.py")]
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        cfg_path = base / "config.json"
        vault_dir = base / "vault"
        env = dict(os.environ, AWA_CONFIG_PATH=str(cfg_path))

        def run_cli(args, expect=0):
            p = subprocess.run(cli + args, capture_output=True, text=True, env=env)
            check(p.returncode == expect, f"CLI {args} exit {p.returncode}: {p.stderr}")
            return json.loads(p.stdout) if p.stdout.strip() else {}

        run_cli(["init-local", "--device-id", "PC-E2E", "--environment-id", "codex-desktop", "--vault", str(vault_dir)])

        # Run 1: Verified clean run through full CLI flow.
        r1 = run_cli(["run-start", "--project-id", "P_E2E", "--task-family", "batch_cls", "--description", "Clean N:1 batch"])["run_id"]
        rec1 = {"plan_id": "PLAN_1", "reconciliation_level": "STEP_RECONCILED",
                "planned_steps": [{"step_id": "S1", "planned_units": {"logical_units": 10}}, {"step_id": "S2", "planned_units": {"logical_units": 10}}]}
        rr1 = {"previous_plan_id": "PLAN_1", "new_plan_id": "PLAN_1B", "affected_step_ids": ["S2"]}
        exe1 = {
            "reconciles_plan_id": "PLAN_1B",
            "reconciliation_level": "STEP_RECONCILED",
            "execution_status": "COMPLETED",
            "output_produced": True,
            "delivery_status": "DELIVERED",
            "executed_units": [{"exec_id": "E1", "linked_step_ids": ["S1", "S2"], "relation_to_plan": "N:1_merged",
                                "actual_units": {"logical_units": 20, "batches_executed": 1},
                                "telemetry": {"measurement_status": "MEASURED", "convention": "codex_cached_included_in_input", "input_tokens": 12000, "elapsed_wall_s": 5.0}}],
            "telemetry_raw": {"scope": "coordinator_plus_branches_deduplicated", "convention": "codex_cached_included_in_input",
                              "measurement_status": "MEASURED", "input_tokens": 13000, "elapsed_wall_s": 6.0},
            "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "20/20", "execution_status": "COMPLETED"},
        }
        run_cli(["run-recommend", r1, "--json", json.dumps(rec1)])
        run_cli(["run-reroute", r1, "--json", json.dumps(rr1)])
        out_exe1 = run_cli(["run-execution", r1, "--json", json.dumps(exe1)])
        check(out_exe1["reconciliation"]["status"] == "VERIFIED", f"CLI run-execution verified: {out_exe1['reconciliation']}")
        out_close1 = run_cli([
            "run-close", r1, "--outcome", "FIRST_PASS_ACCEPTED",
            "--acceptance-provenance", "dedicated_human_mechanism",
            "--attested-by", "cli_test_sim_channel",
            "--confirmed-after-delivery", "--pertinent-to-result",
        ])
        check(out_close1["reconciliation"]["status"] == "VERIFIED", "CLI run-close preserves VERIFIED reconciliation")

        # Run 2: Contradictory run (0 units vs 30/30 + total < unit telemetry) recorded immutably, caught operationally, excluded from positives.
        r2 = run_cli(["run-start", "--project-id", "P_E2E", "--task-family", "batch_cls", "--description", "Contradictory run"])["run_id"]
        rec2 = {"plan_id": "PLAN_2", "reconciliation_level": "STEP_RECONCILED",
                "planned_steps": [{"step_id": "S1", "planned_units": {"logical_units": 30}}]}
        exe2 = {
            "reconciles_plan_id": "PLAN_2",
            "reconciliation_level": "STEP_RECONCILED",
            "executed_units": [{"exec_id": "E_BAD", "linked_step_ids": ["S1"], "relation_to_plan": "1:1",
                                "actual_units": {"logical_units": 0, "batches_executed": 0},
                                "telemetry": {"measurement_status": "MEASURED", "convention": "codex_cached_included_in_input", "input_tokens": 22000}}],
            "telemetry_raw": {"scope": "coordinator_plus_branches_deduplicated", "convention": "codex_cached_included_in_input",
                              "measurement_status": "MEASURED", "input_tokens": 13000},
            "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "30/30", "execution_status": "COMPLETED"},
        }
        run_cli(["run-recommend", r2, "--json", json.dumps(rec2)])
        out_exe2 = run_cli(["run-execution", r2, "--json", json.dumps(exe2)])
        check(out_exe2["reconciliation"]["status"] == "INCONSISTENT" and not out_exe2["reconciliation"]["valid"],
              f"CLI catches contradiction live: {out_exe2['reconciliation']}")
        out_close2 = run_cli(["run-close", r2, "--outcome", "FIRST_PASS_ACCEPTED"])
        check(out_close2["reconciliation"]["status"] == "INCONSISTENT", "contradictory run stays INCONSISTENT on close")

        run_cli(["compact"])
        recent = json.loads((vault_dir / "index" / "recent-runs.json").read_text(encoding="utf-8"))
        by_id = {x["run_id"]: x for x in recent}
        check(by_id[r1]["reconciliation_status"] == "VERIFIED" and by_id[r2]["reconciliation_status"] == "INCONSISTENT",
              f"recent-runs preserves reconciliation statuses: {by_id}")

        for ctx_cmd in (["query-context", "--task-family", "batch_cls"], ["--read-only", "--vault", str(vault_dir), "query-context", "--task-family", "batch_cls"]):
            ctx = run_cli(ctx_cmd)
            evc = ctx["evaluative_run_counts"]
            check(evc["reconciliation_verified_outcomes"] == 1 and evc["inconsistent_reconciliation_outcomes"] == 1
                  and evc["positive_outcomes"] == 1 and evc["has_precautionary_negative_signal"] is True
                  and evc["confirmed_human_accepted_outcomes"] == 0,
                  f"{ctx_cmd} excludes INCONSISTENT run from positive outcomes: {evc}")
        ro_attested = ReadOnlyVaultReader(
            vault_root=vault_dir, device_id="D", environment_id="e",
            acceptance_verifier=lambda c: (c.get("acceptance") or {}).get("attested_by") == "cli_test_sim_channel",
        )
        evc_att = ro_attested.query_context(task_family="batch_cls")["evaluative_run_counts"]
        check(evc_att["verified_positive_outcomes"] == 1 and evc_att["confirmed_human_accepted_outcomes"] == 1,
              f"Simulated attested verifier confirms r1 cleanly: {evc_att}")


def run_rc3_anomaly_a_and_b_checks() -> None:
    """Mandatory Anomaly A (9 quantitative cases) & Anomaly B (7 historical/summary/telemetry cases)."""
    import os
    import subprocess
    import tempfile
    from awa_vault import AWAConfig, AWAVault, ReadOnlyVaultReader

    # --- ANOMALY A (§2.3): all 9 quantitative cases ---
    rec100 = {"plan_id": "PA_100", "reconciliation_level": "STEP_RECONCILED", "planned_steps": [{"step_id": "S1", "planned_units": {"logical_units": 100}}]}
    rec30 = {"plan_id": "PA_30", "reconciliation_level": "STEP_RECONCILED", "planned_steps": [{"step_id": "S1", "planned_units": {"logical_units": 30}}]}

    # A1: valid deduplication 100 -> 60 -> 100
    a1 = reconcile_run_plan_and_execution(rec100, {
        "reconciles_plan_id": "PA_100", "reconciliation_level": "STEP_RECONCILED", "deduplication_applied": True,
        "executed_units": [{"exec_id": "E1", "linked_step_ids": ["S1"], "relation_to_plan": "1:1",
                            "actual_units": {"logical_units": 100, "unique_units": 60, "processed_units": 60, "batches_executed": 3, "delivered_units": 100}}],
        "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "100/100", "execution_status": "COMPLETED"},
    })
    check(a1["status"] == "VERIFIED" and a1["quantitative_verification"] == "VERIFIED", f"A1 failed: {a1}")

    # A2: dedup 60 delivered vs 100/100 declared -> INCONSISTENT
    a2 = reconcile_run_plan_and_execution(rec100, {
        "reconciles_plan_id": "PA_100", "reconciliation_level": "STEP_RECONCILED", "deduplication_applied": True,
        "executed_units": [{"exec_id": "E1", "linked_step_ids": ["S1"], "relation_to_plan": "1:1",
                            "actual_units": {"logical_units": 100, "unique_units": 60, "processed_units": 60, "batches_executed": 3, "delivered_units": 60}}],
        "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "100/100", "execution_status": "COMPLETED"},
    })
    check(a2["status"] == "INCONSISTENT" and a2["quantitative_verification"] == "INCONSISTENT", f"A2 failed: {a2}")

    # A3: dedup 0 delivered vs 100/100 declared -> INCONSISTENT
    a3 = reconcile_run_plan_and_execution(rec100, {
        "reconciles_plan_id": "PA_100", "reconciliation_level": "STEP_RECONCILED", "deduplication_applied": True,
        "executed_units": [{"exec_id": "E1", "linked_step_ids": ["S1"], "relation_to_plan": "1:1",
                            "actual_units": {"logical_units": 100, "unique_units": 60, "processed_units": 60, "batches_executed": 3, "delivered_units": 0}}],
        "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "100/100", "execution_status": "COMPLETED"},
    })
    check(a3["status"] == "INCONSISTENT" and a3["quantitative_verification"] == "INCONSISTENT", f"A3 failed: {a3}")

    # A4: 1 delivered + reused_results_count: 0 vs 30/30 -> INCONSISTENT
    a4 = reconcile_run_plan_and_execution(rec30, {
        "reconciles_plan_id": "PA_30", "reconciliation_level": "STEP_RECONCILED", "reused_results_count": 0,
        "executed_units": [{"exec_id": "E1", "linked_step_ids": ["S1"], "relation_to_plan": "1:1",
                            "actual_units": {"logical_units": 1, "processed_units": 1, "batches_executed": 1, "delivered_units": 1}}],
        "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "30/30", "execution_status": "COMPLETED"},
    })
    check(a4["status"] == "INCONSISTENT", f"A4 failed: {a4}")

    # A5: effective sufficient reuse (1 + 29 = 30) -> VERIFIED
    a5 = reconcile_run_plan_and_execution(rec30, {
        "reconciles_plan_id": "PA_30", "reconciliation_level": "STEP_RECONCILED", "reused_results_count": 29,
        "executed_units": [{"exec_id": "E1", "linked_step_ids": ["S1"], "relation_to_plan": "1:1",
                            "actual_units": {"logical_units": 1, "processed_units": 1, "batches_executed": 1, "delivered_units": 1}}],
        "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "30/30", "execution_status": "COMPLETED"},
    })
    check(a5["status"] == "VERIFIED" and a5["quantitative_verification"] == "VERIFIED", f"A5 failed: {a5}")

    # A6: insufficient reuse (1 + 10 = 11 < 30) -> INCONSISTENT
    a6 = reconcile_run_plan_and_execution(rec30, {
        "reconciles_plan_id": "PA_30", "reconciliation_level": "STEP_RECONCILED", "reused_results_count": 10,
        "executed_units": [{"exec_id": "E1", "linked_step_ids": ["S1"], "relation_to_plan": "1:1",
                            "actual_units": {"logical_units": 1, "processed_units": 1, "batches_executed": 1, "delivered_units": 1}}],
        "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "30/30", "execution_status": "COMPLETED"},
    })
    check(a6["status"] == "INCONSISTENT", f"A6 failed: {a6}")

    # A7: insufficient quantitative data (deduplicated without explicit delivered_units) -> PARTIAL
    a7 = reconcile_run_plan_and_execution(rec100, {
        "reconciles_plan_id": "PA_100", "reconciliation_level": "STEP_RECONCILED", "deduplication_applied": True,
        "executed_units": [{"exec_id": "E1", "linked_step_ids": ["S1"], "relation_to_plan": "1:1",
                            "actual_units": {"logical_units": 100, "unique_units": 60, "processed_units": 60, "batches_executed": 3}}],
        "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "100/100", "execution_status": "COMPLETED"},
    })
    check(a7["status"] == "PARTIAL" and a7["quantitative_verification"] == "PARTIAL", f"A7 failed: {a7}")

    # A8: REWORK must NOT inflate final delivered count (15 primary + 15 rework vs 30/30 -> INCONSISTENT)
    a8 = reconcile_run_plan_and_execution(rec30, {
        "reconciles_plan_id": "PA_30", "reconciliation_level": "STEP_RECONCILED",
        "executed_units": [
            {"exec_id": "E1", "linked_step_ids": ["S1"], "relation_to_plan": "1:1",
             "actual_units": {"logical_units": 15, "processed_units": 15, "batches_executed": 1, "delivered_units": 15}},
            {"exec_id": "E2_RW", "linked_step_ids": ["S1"], "relation_to_plan": "REWORK",
             "actual_units": {"logical_units": 15, "processed_units": 15, "batches_executed": 1, "delivered_units": 15}},
        ],
        "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "30/30", "execution_status": "COMPLETED"},
    })
    check(a8["status"] == "INCONSISTENT", f"A8 rework inflation must fail: {a8}")

    # A9: sequential multi-stage pipeline on the same 100 items (Extract 100 -> Classify 100 -> Deliver 100 / or final stage drops to 40)
    rec_pipe = {
        "plan_id": "PA_PIPE", "reconciliation_level": "STEP_RECONCILED",
        "planned_steps": [
            {"step_id": "S1_EXTRACT", "planned_units": {"logical_units": 100}},
            {"step_id": "S2_CLASSIFY", "planned_units": {"logical_units": 100}},
            {"step_id": "S3_DELIVER", "planned_units": {"logical_units": 100}},
        ],
    }
    a9_ok = reconcile_run_plan_and_execution(rec_pipe, {
        "reconciles_plan_id": "PA_PIPE", "reconciliation_level": "STEP_RECONCILED",
        "executed_units": [
            {"exec_id": "E1", "linked_step_ids": ["S1_EXTRACT"], "relation_to_plan": "1:1", "actual_units": {"processed_units": 100, "batches_executed": 1, "delivered_units": 100}},
            {"exec_id": "E2", "linked_step_ids": ["S2_CLASSIFY"], "relation_to_plan": "1:1", "actual_units": {"unique_units": 60, "processed_units": 60, "batches_executed": 2, "delivered_units": 100}},
            {"exec_id": "E3", "linked_step_ids": ["S3_DELIVER"], "relation_to_plan": "1:1", "actual_units": {"processed_units": 100, "batches_executed": 1, "delivered_units": 100}},
        ],
        "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "100/100", "execution_status": "COMPLETED"},
    })
    check(a9_ok["status"] == "VERIFIED" and a9_ok["summary"]["effective_delivered_units"] == 100, f"A9 ok pipeline failed: {a9_ok}")
    a9_drop = reconcile_run_plan_and_execution(rec_pipe, {
        "reconciles_plan_id": "PA_PIPE", "reconciliation_level": "STEP_RECONCILED",
        "executed_units": [
            {"exec_id": "E1", "linked_step_ids": ["S1_EXTRACT"], "relation_to_plan": "1:1", "actual_units": {"processed_units": 100, "batches_executed": 1, "delivered_units": 100}},
            {"exec_id": "E2", "linked_step_ids": ["S2_CLASSIFY"], "relation_to_plan": "1:1", "actual_units": {"unique_units": 60, "processed_units": 60, "batches_executed": 2, "delivered_units": 100}},
            {"exec_id": "E3", "linked_step_ids": ["S3_DELIVER"], "relation_to_plan": "1:1", "actual_units": {"processed_units": 40, "batches_executed": 1, "delivered_units": 40}},
        ],
        "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "100/100", "execution_status": "COMPLETED"},
    })
    check(a9_drop["status"] == "INCONSISTENT" and a9_drop["summary"]["effective_delivered_units"] == 40, f"A9 dropped final stage must fail: {a9_drop}")

    # --- ANOMALY B (§3.3) + E2E flow with SQLite, ReadOnlyVaultReader, rebuild_cache, compact ---
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        cfg = AWAConfig(mode="LOCAL", vault_root=str(base / "vault"), device_id="PC-AB", environment_id="codex-desktop",
                        config_path=base / "cfg.json", cache_db=str(base / "cache.db"))
        cfg.save()
        sim_ver = lambda ctx: (ctx.get("acceptance") or {}).get("attested_by") == "sim_channel"
        sim_acc = {"provenance": "dedicated_human_mechanism", "attested_by": "sim_channel",
                   "confirmed_after_delivery": True, "pertinent_to_result": True}
        v = AWAVault(cfg, acceptance_verifier=sim_ver)
        try:
            # B1: 3 legacy 0.7.1 positive runs without reconciliation/verification evidence -> HISTORICAL_UNVERIFIED
            for i in range(3):
                r = v.start_run(project_id="HIST", task_family="mix_eval", description=f"legacy {i}")["run_id"]
                v.recommend(r, {"pattern": "data_to_insight", "steps": ["python", "reasoning"]})
                v.record_execution(r, {"tool": "python", "result": "ok"})
                v.close_run(r, outcome="FIRST_PASS_ACCEPTED")

            ctx_hist = v.query_context(task_family="mix_eval")["evaluative_run_counts"]
            check(ctx_hist["positive_outcomes"] == 3 and ctx_hist["historical_unverified_positive_outcomes"] == 3
                  and ctx_hist["verified_positive_outcomes"] == 0 and ctx_hist["indicative_sample_maturity"] is False,
                  f"B1 historical runs must not inflate verified counts: {ctx_hist}")

            # B2: 1 legacy 0.7.1 positive run WITH explicit verification evidence -> SUMMARY_VERIFIED
            rb2 = v.start_run(project_id="HIST", task_family="mix_eval", description="legacy explicit verified")["run_id"]
            v.recommend(rb2, {"pattern": "direct"})
            v.record_execution(rb2, {"tool": "python", "delivery_status": "DELIVERED", "verification_results": {"execution_status": "COMPLETED", "process_executed": True, "output_produced": True}})
            v.close_run(rb2, outcome="FIRST_PASS_ACCEPTED", acceptance=sim_acc)

            # B3: 0.8.0 DIRECT TASK with legitimate SUMMARY (no STEP_RECONCILED or telemetry required) -> SUMMARY_VERIFIED
            rb3 = v.start_run(project_id="HIST", task_family="mix_eval", description="0.8.0 direct summary")["run_id"]
            v.record_execution(rb3, {"reconciliation_level": "SUMMARY", "delivery_status": "DELIVERED", "verification_results": {"process_executed": True, "output_produced": True, "execution_status": "COMPLETED", "completeness_ratio": "1/1"}})
            v.close_run(rb3, outcome="FIRST_PASS_ACCEPTED", acceptance=sim_acc)

            # B4: 0.8.0 detailed STEP_RECONCILED WITH verified telemetry -> VERIFIED + telemetry_verified_positive_outcomes += 1
            rb4 = v.start_run(project_id="HIST", task_family="mix_eval", description="0.8.0 full verified")["run_id"]
            v.recommend(rb4, rec30)
            v.record_execution(rb4, {
                "reconciles_plan_id": "PA_30", "reconciliation_level": "STEP_RECONCILED", "delivery_status": "DELIVERED",
                "executed_units": [{"exec_id": "E1", "linked_step_ids": ["S1"], "relation_to_plan": "1:1",
                                    "actual_units": {"logical_units": 30, "batches_executed": 1, "delivered_units": 30},
                                    "telemetry": {"measurement_status": "MEASURED", "convention": "codex_cached_included_in_input", "input_tokens": 5000}}],
                "telemetry_raw": {"scope": "coordinator_plus_branches_deduplicated", "convention": "codex_cached_included_in_input",
                                  "measurement_status": "MEASURED", "input_tokens": 6000},
                "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "30/30", "execution_status": "COMPLETED"},
            })
            v.close_run(rb4, outcome="FIRST_PASS_ACCEPTED", acceptance=sim_acc)

            # B5 + E2E Anomaly A: positive closed run with 0 delivered dedup vs 100/100 -> INCONSISTENT (excluded from positives!)
            rb5 = v.start_run(project_id="HIST", task_family="mix_eval", description="0 delivered inconsistent")["run_id"]
            v.recommend(rb5, rec100)
            v.record_execution(rb5, {
                "reconciles_plan_id": "PA_100", "reconciliation_level": "STEP_RECONCILED", "deduplication_applied": True,
                "executed_units": [{"exec_id": "E1", "linked_step_ids": ["S1"], "relation_to_plan": "1:1",
                                    "actual_units": {"logical_units": 100, "unique_units": 60, "processed_units": 60, "batches_executed": 3, "delivered_units": 0}}],
                "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "100/100", "execution_status": "COMPLETED"},
            })
            v.close_run(rb5, outcome="FIRST_PASS_ACCEPTED")

            # B7: user accepted STEP_RECONCILED WITHOUT economic telemetry -> VERIFIED execution, NOT telemetry_verified
            rb7 = v.start_run(project_id="HIST", task_family="mix_eval", description="no telemetry")["run_id"]
            v.recommend(rb7, rec30)
            v.record_execution(rb7, {
                "reconciles_plan_id": "PA_30", "reconciliation_level": "STEP_RECONCILED", "delivery_status": "DELIVERED",
                "executed_units": [{"exec_id": "E1", "linked_step_ids": ["S1"], "relation_to_plan": "1:1",
                                    "actual_units": {"logical_units": 30, "batches_executed": 1, "delivered_units": 30}}],
                "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "30/30", "execution_status": "COMPLETED"},
            })
            v.close_run(rb7, outcome="FIRST_PASS_ACCEPTED", acceptance=sim_acc)

            # Check B6: mixed combination parity across SQLite query_context, compact/recent-runs, rebuild_cache, and ReadOnlyVaultReader!
            v.compact()
            q_sql = v.query_context(task_family="mix_eval")["evaluative_run_counts"]
            expected_counts = {
                "total_closed": 8,
                "evaluative_closed": 8,
                "positive_outcomes": 7,
                "verified_positive_outcomes": 4,       # rb2, rb3, rb4, rb7
                "step_reconciled_verified_outcomes": 2, # rb4, rb7
                "telemetry_verified_positive_outcomes": 1, # only rb4
                "partial_positive_outcomes": 0,
                "historical_unverified_positive_outcomes": 3, # 3 legacy 0.7.1
                "partial_or_unverified_positive_outcomes": 3,
                "inconsistent_reconciliation_outcomes": 1, # rb5
                "has_precautionary_negative_signal": True,
                "indicative_sample_maturity": True,
                "economic_evidence_maturity": False,
            }
            for k, val in expected_counts.items():
                check(q_sql[k] == val, f"B6 SQLite mismatch on {k}: got {q_sql[k]}, expected {val}; full={q_sql}")

            v.rebuild_cache()
            q_rebuilt = v.query_context(task_family="mix_eval")["evaluative_run_counts"]
            check(q_rebuilt == q_sql, f"B6 rebuild_cache mismatch: {q_rebuilt} vs {q_sql}")

            ro = ReadOnlyVaultReader(vault_root=base / "vault", device_id="PC-AB", environment_id="codex-desktop", acceptance_verifier=sim_ver)
            q_ro = ro.query_context(task_family="mix_eval")["evaluative_run_counts"]
            check(q_ro == q_sql, f"B6 ReadOnlyVaultReader mismatch: {q_ro} vs {q_sql}")

            recent = json.loads((base / "vault" / "index" / "recent-runs.json").read_text(encoding="utf-8"))
            rmap = {r["run_id"]: r for r in recent}
            check(rmap[rb4]["telemetry_verification"] == "VERIFIED" and rmap[rb7]["telemetry_verification"] == "UNAVAILABLE"
                  and rmap[rb5]["reconciliation_status"] == "INCONSISTENT", f"compact recent-runs mismatch: {rmap}")
        finally:
            v.close()


def main() -> None:
    run_reconciliation_checks()
    run_cli_end_to_end_reconciliation_check()
    run_rc3_anomaly_a_and_b_checks()
    print(f"AWA v{VERSION} reconciliation test: PASS")


if __name__ == "__main__":
    main()
