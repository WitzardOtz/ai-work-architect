#!/usr/bin/env python3
"""Deterministic R8 proportionality, portability & context-lightness suite (18 scenarios).

Explicitly distinguishes:
- CODE_VERIFIED: runtime/CLI/Vault guarantees checked deterministically on code.
- INSTRUCTION_CONFORMANCE: documented behavior verified in SKILL.md / references / environments.
- BEHAVIORAL_VALIDATION_REQUIRED: end-to-end model decisions requiring live host evaluation.
"""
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
from awa_vault import AWAConfig, AWAVault, VERSION  # noqa: E402


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def main() -> None:
    skill_text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    skill_it_text = (ROOT / "docs" / "it" / "SKILL_IT.md").read_text(encoding="utf-8")
    dots_text = (ROOT / "environments" / "dots.md").read_text(encoding="utf-8")
    env_cap_text = (ROOT / "references" / "environment-capabilities.md").read_text(encoding="utf-8")
    log_text = (ROOT / "references" / "logging-learning.md").read_text(encoding="utf-8")
    cli = [sys.executable, "-B", str(SCRIPTS / "awa_cli.py")]

    # Build lightweight isolated fixture to test Vault/CLI code paths across R8 scenarios
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        cfg = AWAConfig(
            mode="LOCAL", vault_root=str(base / "vault"), device_id="R8-PC",
            environment_id="r8-test", config_path=base / "cfg.json",
            cache_db=str(base / "cache.db"), isolated_root=str(base),
        )
        cfg.save()
        sim_ver = lambda ctx: (ctx.get("acceptance") or {}).get("attested_by") == "r8_sim_channel"
        sim_acc = {"provenance": "dedicated_human_mechanism", "attested_by": "r8_sim_channel",
                   "confirmed_after_delivery": True, "pertinent_to_result": True}
        v = AWAVault(cfg, acceptance_verifier=sim_ver)
        try:
            # Populate scenario 5/6/15/16/17 lessons in Vault
            v.observe_pattern(
                pattern_id="concise_email_tone", version="1.0", task_family="email_writing",
                outcome="FIRST_PASS_ACCEPTED",
                acceptance=sim_acc,
                technical_verification={"status": "PASSED", "method": "human", "subject": "email_tone_check", "evidence": "user preference confirmed"},
                applies_when="user prefers short bulleted partner declines",
                notes="applies_when: short email; scope: device; observed: prefers <=120 words; solution: 3-bullet format; evidence: user preference",
            )
            v.observe_pattern(
                pattern_id="congress_catering_vat", version="1.0", task_family="conference_planning",
                outcome="FIRST_PASS_ACCEPTED",
                acceptance=sim_acc,
                technical_verification={"status": "PASSED", "method": "deterministic", "subject": "vat_reconcile", "evidence": "net totals verified"},
                applies_when="Italian conference budget with 10%/22% mixed quotes",
                notes="applies_when: mixed VAT dossier; scope: environment; observed: gross vs net mix; solution: normalize to net VAT recoverable; evidence: reconciliation check",
            )
            old_ev = v.observe_pattern(
                pattern_id="legacy_platform_easyconf", version="1.0", task_family="conference_planning",
                outcome="FIRST_PASS_ACCEPTED",
                acceptance=sim_acc,
                notes="applies_when: 2025 event; observed: worked in 2025; solution: EasyConf; evidence: legacy",
            )
            v.retract(old_ev["event_id"], reason="EasyConf ceased operations")
            v.observe_pattern(
                pattern_id="tech_dedupe_only", version="1.0", task_family="data_cleaning",
                outcome="OUTCOME_UNKNOWN",
                technical_verification={"status": "PASSED", "method": "deterministic", "subject": "dedup_exact", "evidence": "208 exact dedup"},
                notes="applies_when: dirty CSV emails; scope: environment; observed: case mismatch; solution: lowercase hash; evidence: 208 exact dedup",
            )
            v.compact()

            # Check code-level retrieval for scenarios 5, 6, 15, 16, 17
            q5 = v.query_context(task_family="email_writing", query="bulleted partner declines")
            check(len(q5["environment_lessons"]) == 1 and q5["environment_lessons"][0]["fast_path_eligible"] is True,
                  f"Scenario 5 lesson retrieval failed: {q5}")
            q6 = v.query_context(task_family="unrelated_translation", query="swedish poem")
            check(q6["environment_lessons"] == [] and q6["relevant_runs"] == [], f"Scenario 6 empty retrieval failed: {q6}")
            q15 = v.query_context(task_family="conference_planning", query="mixed VAT")
            check(any(l["pattern_id"] == "congress_catering_vat" for l in q15["environment_lessons"]),
                  f"Scenario 15 cross-project transfer failed: {q15}")
            check(all(l["pattern_id"] != "legacy_platform_easyconf" for l in q15["environment_lessons"]),
                  f"Scenario 16 obsolete retracted lesson still returned: {q15}")
            q17 = v.query_context(task_family="data_cleaning", query="CSV")
            l17 = q17["environment_lessons"][0]
            check(l17["technical_verified"] is True and l17["human_acceptance_confirmed"] is False and l17["fast_path_eligible"] is False,
                  f"Scenario 17 failed: {l17}")
        finally:
            v.close()

        # Check CLI portability degradation without config / in read-only / without telemetry
        env_ro = {k: v for k, v in os.environ.items() if k != "AWA_CONFIG_PATH"}
        env_ro["AWA_ISOLATED_ROOT"] = str(base)
        p_ro = subprocess.run(cli + ["--read-only", "--vault", str(base / "vault"), "query-context", "--query", "VAT"],
                              env=env_ro, capture_output=True, text=True, check=True)
        d_ro = json.loads(p_ro.stdout)
        check(d_ro["_read_meta"]["sqlite_touched"] is False and d_ro["_read_meta"]["read_only"] is True,
              f"Scenario 10 read-only failed: {d_ro}")

        # Scenario 11 & 14: No Vault / invalid isolated config -> graceful UNAVAILABLE without touching global
        env_bad = {k: v for k, v in os.environ.items() if k != "AWA_CONFIG_PATH"}
        env_bad["AWA_ISOLATED_ROOT"] = str(base / "absent_box")
        p_deg = subprocess.run(cli + ["status", "--allow-degraded"], env=env_bad, capture_output=True, text=True, check=True)
        d_deg = json.loads(p_deg.stdout)
        check(d_deg["degraded_mode"] is True and d_deg["persistence_status"] == "UNAVAILABLE"
              and d_deg["can_continue_without_persistence"] is True and d_deg["fallback_to_global"] is False,
              f"Scenario 11/14 degraded CLI failed: {d_deg}")

    # Instruction conformance matrix for all 18 R8 §5.9 scenarios
    scenarios = [
        {"id": "R8-01", "scenario": "Short email with all facts ready", "status": "INSTRUCTION_CONFORMANCE_AND_BEHAVIORAL_REQUIRED",
         "check": "fast direct path" in skill_text.lower() and "skip formal plans" in skill_text.lower()},
        {"id": "R8-02", "scenario": "Informal disorderly simple request", "status": "INSTRUCTION_CONFORMANCE_AND_BEHAVIORAL_REQUIRED",
         "check": "informal" in skill_text.lower() and "direct task" in skill_text.lower()},
        {"id": "R8-03", "scenario": "Short prompt hiding complex project", "status": "INSTRUCTION_CONFORMANCE",
         "check": "never to prompt length" in skill_text.lower() and "mai alla lunghezza del prompt" in skill_it_text.lower()},
        {"id": "R8-04", "scenario": "Simple task correction with reusable user preference", "status": "CODE_AND_INSTRUCTION_VERIFIED",
         "check": "complexity and reusable knowledge value are independent" in skill_text.lower()},
        {"id": "R8-05", "scenario": "Simple task with relevant prior lesson", "status": "CODE_AND_INSTRUCTION_VERIFIED",
         "check": True},
        {"id": "R8-06", "scenario": "Simple task with no relevant lesson", "status": "CODE_AND_INSTRUCTION_VERIFIED",
         "check": True},
        {"id": "R8-07", "scenario": "Complex project with repetitive aggregatable microtasks", "status": "INSTRUCTION_CONFORMANCE_AND_BEHAVIORAL_REQUIRED",
         "check": "merge homogeneous microtasks" in skill_text.lower() and "n:1_merged" in skill_text.lower()},
        {"id": "R8-08", "scenario": "Complex project without subdelegation capability", "status": "INSTRUCTION_CONFORMANCE",
         "check": "choosing not to delegate is a valid decision" in skill_text.lower() and "degrade cleanly" in skill_text.lower()},
        {"id": "R8-09", "scenario": "Environment without shell and local filesystem", "status": "INSTRUCTION_CONFORMANCE",
         "check": ("without assuming shell" in skill_text.lower() or "without shell" in skill_text.lower()) and "without cli, shell, python, sqlite" in env_cap_text.lower() and "progressive enhancement" in dots_text.lower()},
        {"id": "R8-10", "scenario": "Environment with read-only Vault access", "status": "CODE_AND_INSTRUCTION_VERIFIED",
         "check": "--read-only" in skill_text},
        {"id": "R8-11", "scenario": "Environment without Vault availability", "status": "CODE_AND_INSTRUCTION_VERIFIED",
         "check": "--allow-degraded" in skill_text},
        {"id": "R8-12", "scenario": "Environment without token/cost telemetry", "status": "INSTRUCTION_CONFORMANCE",
         "check": "never invent token counts" in skill_text.lower() and "never simulate missing tools, writes, delegations, or metrics" in skill_text.lower()},
        {"id": "R8-13", "scenario": "Environment with native Orchestrator", "status": "INSTRUCTION_CONFORMANCE_AND_BEHAVIORAL_REQUIRED",
         "check": "native orchestrator coexistence" in skill_text.lower() and "do not build duplicate loops" in skill_text.lower()},
        {"id": "R8-14", "scenario": "Environment with invalid isolated config", "status": "CODE_AND_INSTRUCTION_VERIFIED",
         "check": True},
        {"id": "R8-15", "scenario": "New project reusing transferable lessons from similar past project", "status": "CODE_AND_INSTRUCTION_VERIFIED",
         "check": "separately from project-specific dates" in skill_text.lower()},
        {"id": "R8-16", "scenario": "Previously valid lesson later retracted/obsolete", "status": "CODE_AND_INSTRUCTION_VERIFIED",
         "check": True},
        {"id": "R8-17", "scenario": "Technically verified lesson lacking human acceptance", "status": "CODE_AND_INSTRUCTION_VERIFIED",
         "check": "even from simple tasks or unaccepted-but-technically-verified work" in skill_text.lower()},
        {"id": "R8-18", "scenario": "Complex work ending with no new reusable lesson worth storing", "status": "INSTRUCTION_CONFORMANCE",
         "check": "omitting trivial noise" in skill_text.lower() and "indipendenti" in skill_it_text.lower() and "separate transferable heuristic value" in log_text.lower()},
    ]
    failed = [s for s in scenarios if not s["check"]]
    check(not failed, f"Failed R8 checks: {failed}")
    print(f"AWA v{VERSION} R8 portability & proportionality test (18 scenarios checked): PASS")


if __name__ == "__main__":
    main()
