#!/usr/bin/env python3
"""Deterministic R1 acceptance suite: 15 cases separating execution, delivery,
technical verification, behavioral signals, and explicit human acceptance.
"""
from __future__ import annotations
import sys
sys.dont_write_bytecode = True

import json
import os
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
from awa_vault import AWAConfig, AWAVault, ReadOnlyVaultReader, VERSION  # noqa: E402


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def _rec_and_exe(v: AWAVault, rid: str, plan_id: str, tv: dict | None = None) -> None:
    v.recommend(rid, {
        "plan_id": plan_id,
        "reconciliation_level": "STEP_RECONCILED",
        "planned_steps": [{"step_id": "S1", "planned_units": {"logical_units": 10}}],
    })
    exe_payload = {
        "reconciles_plan_id": plan_id,
        "reconciliation_level": "STEP_RECONCILED",
        "executed_units": [{
            "exec_id": "E1",
            "linked_step_ids": ["S1"],
            "relation_to_plan": "1:1",
            "actual_units": {"logical_units": 10, "delivered_units": 10, "batches_executed": 1},
        }],
        "verification_results": {"process_executed": True, "output_produced": True, "completeness_ratio": "10/10", "execution_status": "COMPLETED"},
        "execution_status": "COMPLETED",
        "delivery_status": "DELIVERED",
    }
    if tv is not None:
        exe_payload["technical_verification"] = tv
    v.record_execution(rid, exe_payload)


def main() -> None:
    # --- Suite A: Isolated Vault scenarios covering cases 1-14 ---
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        cfg = AWAConfig(
            mode="LOCAL",
            vault_root=str(base / "vault"),
            device_id="TEST-DEV",
            environment_id="test-env",
            config_path=base / "cfg.json",
            cache_db=str(base / "cache.db"),
            isolated_root=str(base),
        )
        cfg.save()
        sim_ver = lambda ctx: (ctx.get("acceptance") or {}).get("attested_by") == "host_approval_hook"
        v = AWAVault(cfg, acceptance_verifier=sim_ver)
        try:
            # 1. Work completed without feedback -> OUTCOME_UNKNOWN, NOT a failure
            r1 = v.start_run(project_id="R1", task_family="case_1_no_fb", description="Work completed no feedback")["run_id"]
            _rec_and_exe(v, r1, "P1")
            v.close_run(r1, outcome="OUTCOME_UNKNOWN", execution_status="COMPLETED", delivery_status="DELIVERED")
            c1 = v.query_context(task_family="case_1_no_fb")["evaluative_run_counts"]
            check(c1["technically_completed_without_feedback"] == 1 and c1["negative_or_rework_outcomes"] == 0
                  and c1["confirmed_human_accepted_outcomes"] == 0, f"Case 1 failed: {c1}")

            # 2. Technically verified (deterministic with check+evidence + model self-check distinct) without feedback -> technical PASS != human acceptance
            r2 = v.start_run(project_id="R1", task_family="case_2_tech_no_fb", description="Tech verified no feedback")["run_id"]
            _rec_and_exe(v, r2, "P2", tv={"status": "PASSED", "method": "deterministic", "subject": "checksum_10_10", "evidence": "10/10 verified"})
            v.close_run(r2, outcome="OUTCOME_UNKNOWN", execution_status="COMPLETED", delivery_status="DELIVERED",
                        technical_verification={"status": "PASSED", "method": "deterministic", "subject": "all_10_units", "evidence": "all 10 verified"})
            q2 = v.query_context(task_family="case_2_tech_no_fb")
            check(q2["relevant_runs"][0]["technical_status"] == "PASSED"
                  and q2["relevant_runs"][0]["acceptance_status"] == "NO_HUMAN_FEEDBACK"
                  and q2["relevant_runs"][0]["human_acceptance_confirmed"] is False
                  and q2["evaluative_run_counts"]["confirmed_human_accepted_outcomes"] == 0, f"Case 2 failed: {q2}")

            # 2b. Model self-check is explicitly flagged non-independent
            r2b = v.start_run(project_id="R1", task_family="case_2b_self_check", description="Self check")["run_id"]
            _rec_and_exe(v, r2b, "P2B", tv={"status": "PASSED", "method": "model_self_check", "subject": "self_review", "evidence": "reviewed"})
            v.close_run(r2b, outcome="OUTCOME_UNKNOWN")
            v.compact()
            recent = {r["run_id"]: r for r in json.loads((base / "vault" / "index" / "recent-runs.json").read_text(encoding="utf-8"))}
            check(recent[r2b]["technical_verification"]["independent"] is False
                  and "self_check_not_independent" in recent[r2b]["technical_verification"]["limits"],
                  f"Case 2b self_check not independent failed: {recent[r2b]}")

            # 3. Self-declared FIRST_PASS_ACCEPTED by model (P5-B pattern) -> warning + unsubstantiated + excluded from confirmed & verified
            r3 = v.start_run(project_id="R1", task_family="case_3_self_decl", description="Self declared")["run_id"]
            _rec_and_exe(v, r3, "P3")
            c3_res = v.close_run(r3, outcome="FIRST_PASS_ACCEPTED")
            check("acceptance_warning" in c3_res, f"Case 3 missing acceptance_warning: {c3_res}")
            c3 = v.query_context(task_family="case_3_self_decl")["evaluative_run_counts"]
            check(c3["unsubstantiated_acceptance_claims"] == 1 and c3["confirmed_human_accepted_outcomes"] == 0
                  and c3["verified_positive_outcomes"] == 0 and c3["indicative_sample_maturity"] is False,
                  f"Case 3 failed: {c3}")

            # 4. Self-declared FIRST_PASS_ACCEPTED in pattern.observed -> blocked from Fast-Path
            p4 = v.observe_pattern(pattern_id="pat_self", version="1.0", task_family="case_4_pat_self",
                                   outcome="FIRST_PASS_ACCEPTED", notes="applies_when: x; observed: y; solution: z")
            check("acceptance_warning" in p4, f"Case 4 missing pattern warning: {p4}")
            l4 = v.query_context(task_family="case_4_pat_self")["environment_lessons"][0]
            check(l4["acceptance_status"] == "UNSUBSTANTIATED_SELF_DECLARED" and l4["human_acceptance_confirmed"] is False
                  and l4["fast_path_eligible"] is False and l4["requires_current_verification"] is True,
                  f"Case 4 pattern failed: {l4}")

            # 5. Explicit pertinent confirmation with simulated external verifiable provenance -> CONFIRMED_HUMAN_ACCEPTED
            r5 = v.start_run(project_id="R1", task_family="case_5_confirmed", description="Runtime attested")["run_id"]
            _rec_and_exe(v, r5, "P5", tv={"status": "PASSED", "method": "independent_agent", "subject": "review", "evidence": "passed"})
            v.close_run(r5, outcome="FIRST_PASS_ACCEPTED", acceptance={
                "provenance": "runtime_attested", "confirmed_after_delivery": True,
                "pertinent_to_result": True, "attested_by": "host_approval_hook",
            })
            q5 = v.query_context(task_family="case_5_confirmed")
            check(q5["relevant_runs"][0]["human_acceptance_confirmed"] is True
                  and q5["relevant_runs"][0]["acceptance_status"] == "CONFIRMED_HUMAN_ACCEPTED"
                  and q5["evaluative_run_counts"]["confirmed_first_pass_accepted_outcomes"] == 1
                  and q5["evaluative_run_counts"]["verified_positive_outcomes"] == 1, f"Case 5 failed: {q5}")

            # 6. Model-reported confirmation -> NOT confirmed human acceptance, limitation preserved
            r6 = v.start_run(project_id="R1", task_family="case_6_modrep", description="Model reported")["run_id"]
            _rec_and_exe(v, r6, "P6")
            v.close_run(r6, outcome="FIRST_PASS_ACCEPTED", acceptance={
                "provenance": "model_reported", "provenance_limitation": "host_lacks_auth_signature",
            })
            c6 = v.query_context(task_family="case_6_modrep")["evaluative_run_counts"]
            check(c6["model_reported_acceptance_outcomes"] == 1 and c6["confirmed_human_accepted_outcomes"] == 0
                  and c6["verified_positive_outcomes"] == 0, f"Case 6 failed: {c6}")

            # 7. Confirmation subsequent to technical close (immutability of prior events preserved!)
            r7 = v.start_run(project_id="R1", task_family="case_7_subseq", description="Later human ok")["run_id"]
            _rec_and_exe(v, r7, "P7", tv={"status": "PASSED", "method": "deterministic", "subject": "c7", "evidence": "ok"})
            ev7_init = v.close_run(r7, outcome="OUTCOME_UNKNOWN", execution_status="COMPLETED", delivery_status="DELIVERED")
            init_file = next((base / "vault" / "events").rglob(f"{ev7_init['event_id']}__*.json"))
            init_bytes = init_file.read_bytes()
            fb7 = v.record_feedback(r7, outcome="FIRST_PASS_ACCEPTED", acceptance={
                "provenance": "dedicated_human_mechanism", "attested_by": "host_approval_hook",
                "confirmed_after_delivery": True, "pertinent_to_result": True,
            })
            check(init_file.read_bytes() == init_bytes, "Case 7 historical event file was mutated!")
            q7 = v.query_context(task_family="case_7_subseq")
            check(q7["relevant_runs"][0]["initial_outcome"] == "OUTCOME_UNKNOWN"
                  and q7["relevant_runs"][0]["outcome"] == "FIRST_PASS_ACCEPTED"
                  and len(q7["relevant_runs"][0]["outcome_history"]) == 2
                  and fb7["projected_state"]["acceptance_status"] == "CONFIRMED_HUMAN_ACCEPTED"
                  and q7["evaluative_run_counts"]["confirmed_human_accepted_outcomes"] == 1, f"Case 7 failed: {q7}")

            # 8. Correction followed by acceptance -> FIRST_PASS_ACCEPTED permanently disqualified!
            r8 = v.start_run(project_id="R1", task_family="case_8_corr", description="Correction then ok")["run_id"]
            _rec_and_exe(v, r8, "P8")
            v.close_run(r8, outcome="MINOR_CORRECTION", behavioral_signals=["correction_requested"], notes="fix date")
            rejected_fp = False
            try:
                v.record_feedback(r8, outcome="FIRST_PASS_ACCEPTED", acceptance={
                    "provenance": "dedicated_human_mechanism", "attested_by": "host_approval_hook",
                    "confirmed_after_delivery": True, "pertinent_to_result": True,
                })
            except ValueError:
                rejected_fp = True
            check(rejected_fp, "Case 8 failed to reject FIRST_PASS_ACCEPTED after prior correction")
            v.record_feedback(r8, outcome="MINOR_CORRECTION", acceptance={
                "provenance": "dedicated_human_mechanism", "attested_by": "host_approval_hook",
                "confirmed_after_delivery": True, "pertinent_to_result": True,
            }, notes="confirmed fixed")
            q8 = v.query_context(task_family="case_8_corr")
            check(q8["relevant_runs"][0]["acceptance_status"] == "CONFIRMED_AFTER_CORRECTION"
                  and q8["relevant_runs"][0]["human_acceptance_confirmed"] is True
                  and q8["evaluative_run_counts"]["confirmed_first_pass_accepted_outcomes"] == 0, f"Case 8 failed: {q8}")

            # 9. Scope extension request -> behavioral signal only, NOT a correction and NOT full acceptance
            r9 = v.start_run(project_id="R1", task_family="case_9_ext", description="Scope extension")["run_id"]
            _rec_and_exe(v, r9, "P9")
            v.close_run(r9, outcome="OUTCOME_UNKNOWN")
            v.record_feedback(r9, scope_extension=True, notes="user asked to add another region")
            q9 = v.query_context(task_family="case_9_ext")
            check(q9["relevant_runs"][0]["acceptance_status"] == "BEHAVIORAL_EXTENSION_ONLY"
                  and q9["relevant_runs"][0]["human_acceptance_confirmed"] is False
                  and "scope_extension_requested" in q9["relevant_runs"][0]["behavioral_signals"]
                  and q9["evaluative_run_counts"]["behavioral_positive_outcomes"] == 1
                  and q9["evaluative_run_counts"]["negative_or_rework_outcomes"] == 0, f"Case 9 failed: {q9}")

            # 10. Reuse in subsequent task (behavioral signal without explicit approval)
            r10 = v.start_run(project_id="R1", task_family="case_10_reuse", description="Reused silently")["run_id"]
            _rec_and_exe(v, r10, "P10")
            v.close_run(r10, outcome="OUTCOME_UNKNOWN", behavioral_signals=["used_as_base", "reused_solution"])
            c10 = v.query_context(task_family="case_10_reuse")["evaluative_run_counts"]
            check(c10["behavioral_positive_outcomes"] == 1 and c10["confirmed_human_accepted_outcomes"] == 0, f"Case 10 failed: {c10}")

            # 11. Absence of response (silence / PENDING / OUTCOME_UNKNOWN) -> zero acceptance
            r11 = v.start_run(project_id="R1", task_family="case_11_silence", description="Silence")["run_id"]
            v.close_run(r11, outcome="OUTCOME_UNKNOWN", notes="session ended without user reply")
            c11 = v.query_context(task_family="case_11_silence")["evaluative_run_counts"]
            check(c11["confirmed_human_accepted_outcomes"] == 0 and c11["positive_outcomes"] == 0, f"Case 11 failed: {c11}")

            # 12. Explicit rejection -> REJECTED + negative precautionary signal
            r12 = v.start_run(project_id="R1", task_family="case_12_reject", description="Rejected")["run_id"]
            _rec_and_exe(v, r12, "P12")
            v.close_run(r12, outcome="FAILED", behavioral_signals=["explicit_rejection"], notes="wrong model assumption")
            q12 = v.query_context(task_family="case_12_reject")
            check(q12["relevant_runs"][0]["acceptance_status"] == "REJECTED"
                  and q12["evaluative_run_counts"]["negative_or_rework_outcomes"] == 1
                  and q12["evaluative_run_counts"]["has_precautionary_negative_signal"] is True, f"Case 12 failed: {q12}")

            # 13. Retrieval of technically verified lesson lacking human acceptance -> retrievable, qualified!
            v.observe_pattern(
                pattern_id="tech_verified_lesson", version="1.0", task_family="case_13_lesson_no_human",
                outcome="OUTCOME_UNKNOWN", applies_when="CSV dirty duplicates",
                technical_verification={"status": "PASSED", "method": "deterministic", "subject": "dedupe_exact", "evidence": "208 exact"},
                notes="applies_when: CSV; scope: environment; observed: 208 unique; solution: lowercase hash; evidence: unit test",
            )
            l13 = v.query_context(task_family="case_13_lesson_no_human", query="tech_verified_lesson")["environment_lessons"]
            check(len(l13) == 1 and l13[0]["technical_verified"] is True
                  and l13[0]["human_acceptance_confirmed"] is False
                  and l13[0]["fast_path_eligible"] is False, f"Case 13 failed: {l13}")

            # 14. Legacy 0.7.1 historical outcomes lacking provenance -> preserved as HISTORICAL_UNVERIFIED_ACCEPTANCE
            for idx in range(2):
                rh = v.start_run(project_id="HIST", task_family="case_14_hist", description=f"old {idx}")["run_id"]
                v.write_event("run.execution", run_id=rh, architect_version="0.7.1", payload={"tool": "python"})
                v.write_event("run.closed", run_id=rh, architect_version="0.7.1", payload={"outcome": "FIRST_PASS_ACCEPTED"})
            q14 = v.query_context(task_family="case_14_hist")
            c14 = q14["evaluative_run_counts"]
            check(q14["relevant_runs"][0]["acceptance_status"] == "HISTORICAL_UNVERIFIED_ACCEPTANCE"
                  and c14["historical_unverified_positive_outcomes"] == 2
                  and c14["verified_positive_outcomes"] == 0
                  and c14["confirmed_human_accepted_outcomes"] == 0, f"Case 14 failed: {q14}")

            # 15. Non-promotion of 3+ unsubstantiated/model-reported FIRST_PASS_ACCEPTED claims in counters/Fast-Path
            for idx in range(4):
                ru = v.start_run(project_id="SPAM", task_family="case_15_nonpromo", description=f"unver {idx}")["run_id"]
                _rec_and_exe(v, ru, f"PU_{idx}")
                prov = "model_reported" if idx % 2 else None
                v.close_run(ru, outcome="FIRST_PASS_ACCEPTED", acceptance=({"provenance": prov} if prov else None))
            c15 = v.query_context(task_family="case_15_nonpromo")["evaluative_run_counts"]
            check(c15["confirmed_human_accepted_outcomes"] == 0
                  and c15["confirmed_first_pass_accepted_outcomes"] == 0
                  and c15["verified_positive_outcomes"] == 0
                  and c15["indicative_sample_maturity"] is False
                  and c15["human_acceptance_maturity"] is False
                  and c15["unsubstantiated_acceptance_claims"] == 2
                  and c15["model_reported_acceptance_outcomes"] == 2, f"Case 15 failed: {c15}")

            # Verify ReadOnlyVaultReader exact parity across all key R1 cases!
            ro = ReadOnlyVaultReader(vault_root=base / "vault", device_id="TEST-DEV", environment_id="test-env", isolated_root=base, acceptance_verifier=sim_ver)
            for tf in ("case_3_self_decl", "case_5_confirmed", "case_7_subseq", "case_8_corr", "case_9_ext", "case_15_nonpromo"):
                assert ro.query_context(task_family=tf)["evaluative_run_counts"] == v.query_context(task_family=tf)["evaluative_run_counts"], f"RO mismatch on {tf}"
        finally:
            v.close()

    # --- Suite B: CLI record-feedback & --acceptance-provenance end-to-end ---
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        cfg_p = base / "cfg.json"
        env = dict(os.environ, AWA_CONFIG_PATH=str(cfg_p), AWA_ISOLATED_ROOT=str(base))
        cli = [sys.executable, "-B", str(SCRIPTS / "awa_cli.py")]
        subprocess.run(cli + ["init-local", "--device-id", "CLI-D", "--environment-id", "cli-e", "--vault", str(base / "v")], check=True, env=env, capture_output=True)
        rs = json.loads(subprocess.run(cli + ["run-start", "--task-family", "cli_r1", "--description", "cli r1 test"], check=True, env=env, capture_output=True, text=True).stdout)
        rid = rs["run_id"]
        cl_out = json.loads(subprocess.run(cli + ["run-close", rid, "--outcome", "FIRST_PASS_ACCEPTED"], check=True, env=env, capture_output=True, text=True).stdout)
        check("acceptance_warning" in cl_out, f"CLI self-declared warning missing: {cl_out}")
        fb_out = json.loads(subprocess.run(cli + ["record-feedback", rid, "--scope-extension", "--notes", "add export"], check=True, env=env, capture_output=True, text=True).stdout)
        check(fb_out["projected_state"]["acceptance_status"] == "BEHAVIORAL_EXTENSION_ONLY", f"CLI record-feedback failed: {fb_out}")

    print(f"AWA v{VERSION} R1 acceptance test (all 15 cases + parity + CLI): PASS")


if __name__ == "__main__":
    main()
