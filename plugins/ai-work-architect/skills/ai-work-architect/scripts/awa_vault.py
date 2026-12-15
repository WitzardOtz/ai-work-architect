#!/usr/bin/env python3
"""AI Work Architect persistent event vault (event schema 1.0).

Stdlib only. The canonical state is an immutable event store. A local SQLite
cache/index is disposable and can always be rebuilt from event files.

Modes:
- LOCAL: canonical event vault on this device.
- SHARED_GOOGLE_DRIVE: canonical event vault in a Google Drive-synced folder.

The same event schema can also be written by a cloud Drive adapter. Cloud
connectors should create final immutable JSON event files and never edit an
existing event.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import secrets
import shutil
import sqlite3
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

VERSION = "0.8.0-rc4"
SCHEMA_VERSION = "1.0"
# Bump when projection logic changes: a cache built by older logic is rebuilt from events.
CACHE_VERSION = "0.16"
CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
ALLOWED_OUTCOMES = {
    "FIRST_PASS_ACCEPTED",
    "MINOR_CORRECTION",
    "MAJOR_CORRECTION",
    "REROUTED",
    "FAILED",
    "ABANDONED",
    "OUTCOME_UNKNOWN",
}
RECONCILIATION_LEVELS = {"SUMMARY", "STEP_RECONCILED"}
RELATION_TO_PLAN_VALUES = {
    "1:1",
    "1:N_split",
    "N:1_merged",
    "N:M_restructured",
    "ADDED_UNPLANNED",
    "REPLACED",
    "REWORK",
    "SUMMARY_UNLINKED",
}
POINTWISE_PLAN_RELATIONS = {
    "1:1",
    "1:N_split",
    "N:1_merged",
    "N:M_restructured",
    "REPLACED",
    "REWORK",
}
ZERO_OF_N_RE = re.compile(r"^0/([1-9]\d*)$")
RATIO_RE = re.compile(r"^(\d+)\s*/\s*(\d+)$")
QUANT_INT_FIELDS = (
    "logical_units",
    "unique_units",
    "processed_units",
    "delivered_units",
    "reused_units",
    "reconstructed_units",
    "batches",
    "batches_executed",
    "expected_exceptions",
    "exceptions_observed",
    "extra_attempts",
    "rework_batches",
    "verified_units",
)
STRICT_REASONING_IN_OUTPUT_CONVENTIONS = {
    "codex_cached_included_in_input",
    "openai_reasoning_included_in_output",
}
TECHNICAL_VERIFICATION_STATUSES = {"PASSED", "FAILED", "PARTIAL", "NOT_PERFORMED", "UNAVAILABLE"}
PROJECTED_TECHNICAL_STATUSES = TECHNICAL_VERIFICATION_STATUSES | {"REPORTED_UNVERIFIABLE", "STALE_PRIOR_DELIVERY"}
TECHNICAL_VERIFICATION_METHODS = {
    "deterministic",
    "independent_agent",
    "model_self_check",
    "human",
    "reported_unverifiable",
    "none",
    "unavailable",
}
INDEPENDENT_VERIFICATION_METHODS = {"deterministic", "independent_agent", "human"}
OUTPUT_STATUSES = {"PRODUCED", "PARTIAL", "NOT_PRODUCED", "UNKNOWN"}
DELIVERY_STATUSES = {"DELIVERED", "PRODUCED_NOT_DELIVERED", "NOT_PRODUCED"}
EXECUTION_STATUSES = {"COMPLETED", "PARTIAL", "FAILED", "NOT_EXECUTED"}
BEHAVIORAL_SIGNALS = {
    "used_as_base",
    "scope_extension_requested",
    "reused_solution",
    "kept_agent_choice",
    "edited_part",
    "correction_requested",
    "explicitly_abandoned",
    "explicit_rejection",
}
POSITIVE_BEHAVIORAL_SIGNALS = {
    "used_as_base",
    "scope_extension_requested",
    "reused_solution",
    "kept_agent_choice",
}
NEGATIVE_BEHAVIORAL_SIGNALS = {
    "edited_part",
    "correction_requested",
    "explicitly_abandoned",
    "explicit_rejection",
}
CORRECTION_BEHAVIORAL_SIGNALS = {"correction_requested"}
ACCEPTANCE_PROVENANCES = {
    "runtime_attested",
    "dedicated_human_mechanism",
    "verifiable_source",
    "model_reported",
    "behavioral_only",
    "unsubstantiated_self_declared",
    "unverified_or_legacy",
    "none",
}
VERIFIED_HUMAN_PROVENANCES = {"runtime_attested", "dedicated_human_mechanism"}
ACTOR_TYPES = {"human", "runtime", "model", "unknown"}

# Block B — Execution Strategy Decision & Reconciliation constants
EXECUTION_STRATEGIES = {"DIRECT", "DETERMINISTIC", "DELEGATE", "BLOCKED"}
RESOURCE_CLASSES = {"current_model", "economy_model", "specialist_model", "tool"}
RESOURCE_SELECTABLE_VALUES = RESOURCE_CLASSES | {"unavailable"}
EFFORT_LEVELS = {"reduced", "ordinary", "high", "inherited"}
EFFORT_SELECTABLE_VALUES = EFFORT_LEVELS | {"unavailable"}
SELECTION_MODES = {"deliberate", "inherited", "unavailable"}
CAPABILITY_BASIS_VALUES = {"verified_in_session", "environment_profile", "unverified", "unavailable"}
AGGREGATION_MODES = {"single", "aggregated", "batched", "exceptions"}
VERIFICATION_MODES = {"automatic", "sampled", "full", "independent"}
QUALITATIVE_LEVELS = {"very_low", "low", "medium", "high"}
INTEGRATION_COST_LEVELS = QUALITATIVE_LEVELS | {"none"}
MEASUREMENT_STATUSES = {"MEASURED", "ESTIMATED", "INFERRED", "UNAVAILABLE"}
RESULT_USABILITY_VALUES = {"usable", "partial", "unusable"}
REWORK_SCOPES = {"none", "partial", "full"}
REPEATABILITY_VERDICTS = {"yes", "no", "with_changes"}
BUDGET_TIMING_MODES = {"pre_execution", "deferred_recording", "retrospective"}
MISSED_OPPORTUNITY_MODES = {
    "known_test_alternative",
    "verified_comparative_evidence",
    "hypothetical_only",
    "insufficient_information",
}
MISSED_OPPORTUNITY_STATUSES = {"RECORDED", "HYPOTHESIS", "NOT_EVALUATED"}
PRIOR_LESSON_EFFECTS = {
    "modified_decision",
    "confirmed_decision",
    "improved_execution",
    "avoided_exploration",
    "excluded_superseded",
    "excluded_retracted",
    "excluded_incompatible",
}
PRIOR_LESSON_ACTIVE_EFFECTS = {
    "modified_decision",
    "confirmed_decision",
    "improved_execution",
    "avoided_exploration",
}
SUPERSEDED_LESSON_OUTCOMES = {"SUPERSEDED", "OBSOLETE", "STALE", "REVOKED"}
ECONOMIC_TELEMETRY_FIELDS = (
    "input_tokens",
    "output_tokens",
    "cached_input_tokens",
    "uncached_input_tokens",
    "reasoning_output_tokens",
    "monetary_cost",
)
MONETARY_METRIC_UNITS = {"monetary_verified", "eur", "usd", "currency", "monetary_cost"}
DURATION_ONLY_METRIC_UNITS = {"elapsed_wall_s", "wall_seconds", "duration_s", "seconds", "ms"}


class IsolationViolationError(ValueError):
    """Raised when a path, config, or read operation escapes an active isolation perimeter."""
    pass
# Event types this version writes and validates. Readers keep unknown types in the
# event table and ignore them in projections, so older versions survive newer events.
EVENT_TYPES = {
    "run.started",
    "run.recommended",
    "run.execution",
    "run.rerouted",
    "run.closed",
    "environment.profile_published",
    "capability.observed",
    "skill.observed",
    "pattern.observed",
    "event.retracted",
}
RESERVED_EVENT_TYPES = {"project.updated", "artifact.registered"}
RUN_EVENT_TYPES = {"run.started", "run.recommended", "run.execution", "run.rerouted", "run.closed"}
HEADER_KEYS = {
    "schema_version", "event_id", "occurred_at", "event_type", "architect_version", "environment",
    "device_id", "run_id", "project_id", "task_family", "summary", "payload",
}
REQUIRED_HEADER_KEYS = {"schema_version", "event_id", "occurred_at", "event_type", "architect_version",
                        "environment", "device_id", "payload"}
ULID_RE = re.compile(r"^[0-7][0-9A-HJKMNP-TV-Z]{25}$")
RUN_ID_RE = re.compile(r"^R_[0-7][0-9A-HJKMNP-TV-Z]{25}$")
UTC_TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?Z$")
FILENAME_RE = re.compile(r"^[A-Za-z0-9._-]+\.json$")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def now_iso() -> str:
    return utc_now().isoformat().replace("+00:00", "Z")


def _encode_crockford(value: int, length: int) -> str:
    chars = []
    for _ in range(length):
        chars.append(CROCKFORD[value & 31])
        value >>= 5
    return "".join(reversed(chars))


def new_ulid() -> str:
    """Generate a sortable ULID-compatible 26-char identifier using stdlib only."""
    ts_ms = int(time.time() * 1000) & ((1 << 48) - 1)
    rnd = secrets.randbits(80)
    return _encode_crockford(ts_ms, 10) + _encode_crockford(rnd, 16)


def safe_slug(value: Optional[str], fallback: str = "na", max_len: int = 48) -> str:
    s = (value or "").strip()
    if not s:
        s = fallback
    s = re.sub(r"[^A-Za-z0-9._-]+", "-", s)
    s = re.sub(r"-+", "-", s).strip("-._")
    return (s or fallback)[:max_len]


def normalize_token(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    s = str(value).strip().lower()
    s = re.sub(r"[\s\-]+", "_", s)
    return re.sub(r"_+", "_", s)


def _is_utc_timestamp(value: Any) -> bool:
    if not isinstance(value, str) or not UTC_TIMESTAMP_RE.match(value):
        return False
    try:
        datetime.fromisoformat(value[:19])
    except ValueError:
        return False
    return True


def _non_empty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def validate_event(event: Any, path: Optional[Path] = None) -> List[str]:
    """Return the problems that make `event` invalid for this version; empty means valid.

    The rules match schemas/event.schema.json. Writers without the CLI (cloud
    connectors, other agents) can run `awa_cli.py validate-event` before upload.
    """
    if not isinstance(event, dict):
        return ["event must be a JSON object"]
    errors: List[str] = []
    missing = sorted(REQUIRED_HEADER_KEYS - set(event))
    if missing:
        errors.append(f"missing header fields: {', '.join(missing)}")
    extra = sorted(set(event) - HEADER_KEYS)
    if extra:
        errors.append(f"unknown header fields: {', '.join(extra)}")
    if "schema_version" in event and event["schema_version"] != SCHEMA_VERSION:
        errors.append(f"schema_version must be {SCHEMA_VERSION!r}")
    eid = event.get("event_id")
    if "event_id" in event and not (isinstance(eid, str) and ULID_RE.match(eid)):
        errors.append("event_id must be a ULID: 26 characters, Crockford base32, uppercase")
    if "occurred_at" in event and not _is_utc_timestamp(event["occurred_at"]):
        errors.append("occurred_at must be a UTC timestamp like 2026-12-03T21:02:00.530Z")
    etype = event.get("event_type")
    if "event_type" in event:
        if etype in RESERVED_EVENT_TYPES:
            errors.append(f"event_type {etype!r} is reserved and not written by this version")
        elif etype not in EVENT_TYPES:
            errors.append(f"unknown event_type {etype!r}; known: {', '.join(sorted(EVENT_TYPES))}")
    for key in ("architect_version", "environment", "device_id"):
        if key in event and not _non_empty_str(event[key]):
            errors.append(f"{key} must be a non-empty string")
    for key in ("project_id", "task_family"):
        if event.get(key) is not None and not _non_empty_str(event[key]):
            errors.append(f"{key} must be null or a non-empty string")
    if "summary" in event and not (isinstance(event["summary"], str) and len(event["summary"]) <= 500):
        errors.append("summary must be a string of at most 500 characters")
    rid = event.get("run_id")
    if rid is not None and not (isinstance(rid, str) and RUN_ID_RE.match(rid)):
        errors.append("run_id must be null or R_ followed by a ULID")
    payload = event.get("payload")
    if "payload" in event and not isinstance(payload, dict):
        errors.append("payload must be a JSON object")
        payload = None
    if payload is not None and etype in EVENT_TYPES:
        errors.extend(_validate_payload(etype, event, payload))
    if path is not None:
        errors.extend(_validate_location(event, Path(path)))
    return errors


def _validate_payload(etype: str, event: Dict[str, Any], payload: Dict[str, Any]) -> List[str]:
    errors: List[str] = []
    if etype in RUN_EVENT_TYPES and not event.get("run_id"):
        errors.append(f"{etype} requires run_id")
    if etype == "run.started" and not _non_empty_str(payload.get("description")):
        errors.append("run.started requires payload.description")
    if etype == "run.closed" and payload.get("outcome") not in ALLOWED_OUTCOMES:
        errors.append(f"run.closed requires payload.outcome in {sorted(ALLOWED_OUTCOMES)}")
    if etype == "environment.profile_published":
        if not isinstance(payload.get("capabilities"), dict):
            errors.append("environment.profile_published requires payload.capabilities as an object")
        if payload.get("last_verified") is not None and not _is_utc_timestamp(payload["last_verified"]):
            errors.append("payload.last_verified must be a UTC timestamp")
    required = {
        "capability.observed": ("resource_id", "capability", "assessment"),
        "skill.observed": ("skill_id", "outcome"),
        "pattern.observed": ("pattern_id", "outcome"),
        "event.retracted": ("reason",),
    }.get(etype, ())
    for key in required:
        if not _non_empty_str(payload.get(key)):
            errors.append(f"{etype} requires payload.{key}")
    if etype == "event.retracted":
        target = payload.get("target_event_id")
        if not (isinstance(target, str) and ULID_RE.match(target)):
            errors.append("event.retracted requires payload.target_event_id as a ULID")
        elif target == event.get("event_id"):
            errors.append("an event cannot retract itself")
    if etype in {"run.recommended", "run.execution", "run.rerouted"}:
        errors.extend(_validate_080_payload_semantics(etype, payload, event_occurred_at=event.get("occurred_at")))
    if etype in {"run.execution", "run.closed", "pattern.observed", "skill.observed", "capability.observed"}:
        errors.extend(_validate_r1_payload(etype, payload))
    return errors


def _validate_r1_payload(etype: str, payload: Dict[str, Any]) -> List[str]:
    """Validate optional R1 separation fields cleanly while preserving 0.7.x/0.8.0 compatibility."""
    errors: List[str] = []
    if "execution_status" in payload and payload["execution_status"] is not None:
        if payload["execution_status"] not in EXECUTION_STATUSES:
            errors.append(f"payload.execution_status must be one of {sorted(EXECUTION_STATUSES)}")
    if "output_produced" in payload and payload["output_produced"] is not None:
        if not isinstance(payload["output_produced"], bool):
            errors.append("payload.output_produced must be boolean")
    if "new_delivery" in payload and payload["new_delivery"] is not None:
        if not isinstance(payload["new_delivery"], bool):
            errors.append("payload.new_delivery must be boolean")
    if "delivery_status" in payload and payload["delivery_status"] is not None:
        if payload["delivery_status"] not in DELIVERY_STATUSES:
            errors.append(f"payload.delivery_status must be one of {sorted(DELIVERY_STATUSES)}")
    for sk in ("delivery_id", "artifact_version"):
        if payload.get(sk) is not None and not _non_empty_str(payload[sk]):
            errors.append(f"payload.{sk} must be a non-empty string")
    if payload.get("delivered_at") is not None and not _is_utc_timestamp(payload["delivered_at"]):
        errors.append("payload.delivered_at must be a UTC timestamp")
    rect = payload.get("rectification")
    if rect is not None:
        if not isinstance(rect, dict) or not _non_empty_str(rect.get("reason")):
            errors.append("payload.rectification must be an object with non-empty reason")
    tv = payload.get("technical_verification")
    if tv is not None:
        if not isinstance(tv, dict):
            errors.append("payload.technical_verification must be an object")
        else:
            st = tv.get("status")
            if st is not None and st not in TECHNICAL_VERIFICATION_STATUSES:
                errors.append(f"payload.technical_verification.status must be one of {sorted(TECHNICAL_VERIFICATION_STATUSES)}")
            meth = tv.get("method")
            if meth is not None and meth not in TECHNICAL_VERIFICATION_METHODS:
                errors.append(f"payload.technical_verification.method must be one of {sorted(TECHNICAL_VERIFICATION_METHODS)}")
    sigs = payload.get("behavioral_signals")
    if sigs is not None:
        if not isinstance(sigs, list) or not all(isinstance(s, str) and s in BEHAVIORAL_SIGNALS for s in sigs):
            errors.append(f"payload.behavioral_signals must be a list of values from {sorted(BEHAVIORAL_SIGNALS)}")
    acc = payload.get("acceptance")
    if acc is not None:
        if not isinstance(acc, dict):
            errors.append("payload.acceptance must be an object")
        else:
            prov = acc.get("provenance")
            if prov is not None and prov not in ACCEPTANCE_PROVENANCES:
                errors.append(f"payload.acceptance.provenance must be one of {sorted(ACCEPTANCE_PROVENANCES)}")
            for bf in ("confirmed_after_delivery", "pertinent_to_result", "prior_correction_required"):
                if bf in acc and acc[bf] is not None and not isinstance(acc[bf], bool):
                    errors.append(f"payload.acceptance.{bf} must be boolean")
            if acc.get("confirmed_at") is not None and not _is_utc_timestamp(acc["confirmed_at"]):
                errors.append("payload.acceptance.confirmed_at must be a UTC timestamp")
            if acc.get("actor_type") is not None and acc["actor_type"] not in ACTOR_TYPES:
                errors.append(f"payload.acceptance.actor_type must be one of {sorted(ACTOR_TYPES)}")
    return errors


VALID_RESULT_STATUSES_PASS = {"PASS", "PASSED", "OK", "SUCCESS"}
VALID_RESULT_STATUSES_FAIL = {"FAIL", "FAILED", "ERROR", "CONTRADICTORY"}
VALID_RESULT_STATUSES_PARTIAL = {"PARTIAL"}
VALID_RESULT_STATUSES_UNKNOWN = {"UNKNOWN", "SKIPPED", "UNAVAILABLE", "NOT_TESTED", "NOT_PERFORMED"}


def _inspect_technical_evidence(tv_raw: Dict[str, Any]) -> Dict[str, Any]:
    """Inspect exit_code, integer counters, structured results, and text evidence strictly."""
    limits: List[str] = []

    def _add_limit(code: str) -> None:
        if code not in limits:
            limits.append(code)

    ec_pos = False
    has_neg = False
    has_bool_ec = False
    if "exit_code" in tv_raw and tv_raw["exit_code"] is not None:
        ec = tv_raw["exit_code"]
        if isinstance(ec, bool):
            has_bool_ec = True
            _add_limit("invalid_boolean_exit_code")
        elif isinstance(ec, int):
            if ec == 0:
                ec_pos = True
            else:
                has_neg = True
                _add_limit("nonzero_exit_code")
        else:
            _add_limit("invalid_exit_code_type")

    passed_checks_val: Optional[int] = None
    if "passed_checks" in tv_raw and tv_raw["passed_checks"] is not None:
        pc = tv_raw["passed_checks"]
        if isinstance(pc, bool) or not isinstance(pc, int) or pc < 0:
            _add_limit("invalid_passed_checks")
        else:
            passed_checks_val = pc

    failed_checks_val: Optional[int] = None
    if "failed_checks" in tv_raw and tv_raw["failed_checks"] is not None:
        fc = tv_raw["failed_checks"]
        if isinstance(fc, bool) or not isinstance(fc, int) or fc < 0:
            _add_limit("invalid_failed_checks")
        else:
            failed_checks_val = fc
            if fc > 0:
                has_neg = True
                _add_limit("failed_checks_nonzero")

    pos_items = 0
    neg_items = 0
    partial_items = 0
    not_executed_items = 0
    contradictory_items = 0
    uninterpretable_results = False
    raw_results = tv_raw.get("results")
    if "results" in tv_raw and raw_results is not None:
        if isinstance(raw_results, (list, dict)):
            items = [raw_results] if isinstance(raw_results, dict) else raw_results
            for item in items:
                if not isinstance(item, dict):
                    continue
                item_claim_pos = False
                item_claim_neg = False
                item_partial = False
                item_not_exec = False
                item_pc_sum = 0
                item_fc_sum = 0

                # Inspect ALL supported fields in this result item without short-circuiting.
                for bkey in ("passed", "ok", "success"):
                    if bkey in item and isinstance(item[bkey], bool):
                        if item[bkey]:
                            item_claim_pos = True
                        else:
                            item_claim_neg = True

                for skey in ("status", "outcome", "result"):
                    if isinstance(item.get(skey), str) and item[skey].strip():
                        st_tok = item[skey].strip().upper()
                        if st_tok in VALID_RESULT_STATUSES_PASS:
                            item_claim_pos = True
                        elif st_tok in VALID_RESULT_STATUSES_FAIL:
                            item_claim_neg = True
                        elif st_tok in VALID_RESULT_STATUSES_PARTIAL:
                            item_partial = True
                        elif st_tok in VALID_RESULT_STATUSES_UNKNOWN:
                            item_not_exec = True

                item_pc = item.get("passed_checks")
                if isinstance(item_pc, int) and not isinstance(item_pc, bool) and item_pc >= 0:
                    if item_pc > 0:
                        item_pc_sum = item_pc
                elif "passed_checks" in item and item_pc is not None:
                    _add_limit("invalid_passed_checks")

                item_fc = item.get("failed_checks")
                if isinstance(item_fc, int) and not isinstance(item_fc, bool) and item_fc >= 0:
                    if item_fc > 0:
                        item_fc_sum = item_fc
                elif "failed_checks" in item and item_fc is not None:
                    _add_limit("invalid_failed_checks")

                # Holistic item classification: contradictory flags within one item never credit positive.
                if item_claim_pos and (item_claim_neg or item_fc_sum > 0 or item_not_exec):
                    contradictory_items += 1
                    neg_items += max(1, item_fc_sum)
                    _add_limit("contradictory_result_item")
                elif item_claim_pos and item_partial:
                    partial_items += 1
                    _add_limit("partial_structured_results")
                elif item_claim_neg:
                    neg_items += max(1, item_fc_sum)
                elif item_partial:
                    partial_items += 1
                    _add_limit("partial_structured_results")
                elif item_not_exec and item_pc_sum == 0 and item_fc_sum == 0:
                    not_executed_items += 1
                else:
                    if item_fc_sum > 0:
                        neg_items += item_fc_sum
                    if item_claim_pos or item_pc_sum > 0:
                        pos_items += max(1 if item_claim_pos else 0, item_pc_sum)

            if items and (pos_items + neg_items + partial_items + not_executed_items + contradictory_items) == 0:
                uninterpretable_results = True
                _add_limit("uninterpretable_structured_results")
            elif neg_items > 0 or contradictory_items > 0:
                has_neg = True
                _add_limit("negative_structured_results")
        else:
            uninterpretable_results = True
            _add_limit("uninterpretable_structured_results")

    passed_count = max(pos_items, passed_checks_val or 0)
    failed_count = max(neg_items, failed_checks_val or 0)
    if failed_count > 0:
        has_neg = True

    only_not_executed_results = (
        not_executed_items > 0
        and pos_items == 0
        and neg_items == 0
        and partial_items == 0
        and contradictory_items == 0
        and (passed_checks_val or 0) == 0
    )
    if only_not_executed_results:
        _add_limit("results_contain_only_not_executed_checks")
    elif not_executed_items > 0 and pos_items > 0:
        partial_items += not_executed_items
        _add_limit("partial_structured_results")

    has_text_evidence = any(_non_empty_str(tv_raw.get(k)) for k in ("evidence", "result", "result_summary", "artifact"))
    results_block_full_pass = bool(
        has_neg
        or contradictory_items > 0
        or partial_items > 0
        or only_not_executed_results
        or uninterpretable_results
    )
    has_positive_signal = (not results_block_full_pass) and (
        ec_pos
        or passed_count > 0
        or (has_text_evidence and not has_bool_ec)
    )
    return {
        "has_positive_signal": bool(has_positive_signal),
        "has_negative_signal": bool(has_neg),
        "has_item_contradiction": contradictory_items > 0,
        "has_nonzero_exit_code": ("nonzero_exit_code" in limits),
        "has_bool_exit_code": has_bool_ec,
        "has_partial_signal": partial_items > 0,
        "has_unknown_signal": not_executed_items > 0,
        "only_not_executed_results": only_not_executed_results,
        "uninterpretable_results": uninterpretable_results,
        "passed_count": passed_count,
        "failed_count": failed_count,
        "partial_count": partial_items,
        "not_executed_count": not_executed_items,
        "limits": limits,
    }


def _evaluate_technical_verification(
    tv_raw: Optional[Dict[str, Any]],
    *,
    verification_verifier: Optional[Callable[[Dict[str, Any]], bool]] = None,
) -> Dict[str, Any]:
    """Evaluate technical verification strictly from check, evidence content, and external verifier."""
    if not isinstance(tv_raw, dict):
        return {
            "status": "UNAVAILABLE",
            "method": "unavailable",
            "qualification": "UNAVAILABLE",
            "independent": False,
            "verified": False,
            "evidence_supported": False,
            "verification_trust_boundary": "none",
            "subject": None,
            "limits": ["no_technical_verification_recorded"],
        }

    raw_st = str(tv_raw.get("status") or "UNAVAILABLE").upper()
    raw_meth = tv_raw.get("method")
    meth = str(raw_meth).strip().lower() if _non_empty_str(raw_meth) else "unavailable"
    if meth not in TECHNICAL_VERIFICATION_METHODS:
        meth = "unavailable"
    subj = next((tv_raw.get(k) for k in ("subject", "check", "check_id", "command", "verifier_id") if _non_empty_str(tv_raw.get(k))), None)
    raw_lim = tv_raw.get("limits")
    limits: List[str] = list(raw_lim) if isinstance(raw_lim, list) else ([str(raw_lim)] if raw_lim else [])

    def _add_limit(code: str) -> None:
        if code not in limits:
            limits.append(code)

    ev_info = _inspect_technical_evidence(tv_raw)
    for lc in ev_info["limits"]:
        _add_limit(lc)

    claimed_ext = tv_raw.get("externally_verified") is True
    has_check = any(_non_empty_str(tv_raw.get(k)) for k in ("subject", "check", "check_id", "command", "verifier_id"))
    has_evidence = ev_info["has_positive_signal"] and not ev_info["has_negative_signal"]

    if raw_st != "PASSED":
        if raw_st not in PROJECTED_TECHNICAL_STATUSES:
            raw_st = "UNAVAILABLE"
        out_nonpass: Dict[str, Any] = {
            "status": raw_st,
            "method": meth,
            "qualification": raw_st,
            "independent": False,
            "verified": False,
            "evidence_supported": False,
            "verification_trust_boundary": "none" if raw_st in {"UNAVAILABLE", "NOT_PERFORMED"} else "caller_supplied_evidence",
            "subject": subj,
            "limits": limits,
        }
        if ev_info["passed_count"] or ev_info["failed_count"]:
            out_nonpass["passed_count"] = ev_info["passed_count"]
            out_nonpass["failed_count"] = ev_info["failed_count"]
        if claimed_ext:
            out_nonpass["claimed_externally_verified"] = True
        return out_nonpass

    # raw_st == "PASSED"
    if meth in {"none", "unavailable"}:
        _add_limit("verification_method_missing_or_unavailable")
        return {
            "status": "UNAVAILABLE",
            "claimed_status": "PASSED",
            "method": meth,
            "qualification": "UNAVAILABLE",
            "independent": False,
            "verified": False,
            "evidence_supported": False,
            "verification_trust_boundary": "none",
            "subject": subj,
            "limits": limits,
        }

    # Explicit negative or intra-item contradictory evidence contradicts a claimed PASSED status.
    if ev_info["has_item_contradiction"] or ev_info["has_negative_signal"]:
        _add_limit("claimed_passed_contradicts_negative_evidence")
        is_mixed_partial = (
            not ev_info["has_item_contradiction"]
            and ev_info["passed_count"] > 0
            and ev_info["failed_count"] > 0
            and not ev_info["has_nonzero_exit_code"]
        )
        res_st = "PARTIAL" if is_mixed_partial else "FAILED"
        out_contra: Dict[str, Any] = {
            "status": res_st,
            "claimed_status": "PASSED",
            "method": meth,
            "qualification": "CONTRADICTORY_EVIDENCE_PARTIAL" if is_mixed_partial else "CONTRADICTORY_EVIDENCE_FAILED",
            "independent": False,
            "verified": False,
            "evidence_supported": False,
            "verification_trust_boundary": "caller_supplied_evidence",
            "subject": subj,
            "passed_count": ev_info["passed_count"],
            "failed_count": ev_info["failed_count"],
            "limits": limits,
        }
        if claimed_ext:
            out_contra["claimed_externally_verified"] = True
        return out_contra

    # Any explicitly partial structured result prevents promoting the full check to PASSED.
    if ev_info["has_partial_signal"]:
        _add_limit("partial_results_do_not_verify_full_pass")
        out_part: Dict[str, Any] = {
            "status": "PARTIAL",
            "claimed_status": "PASSED",
            "method": meth,
            "qualification": "PARTIAL",
            "independent": False,
            "verified": False,
            "evidence_supported": False,
            "verification_trust_boundary": "caller_supplied_evidence",
            "subject": subj,
            "passed_count": ev_info["passed_count"],
            "partial_count": ev_info["partial_count"],
            "limits": limits,
        }
        if claimed_ext:
            out_part["claimed_externally_verified"] = True
        return out_part

    # Results consisting solely of NOT_TESTED / NOT_PERFORMED / UNKNOWN items do not prove execution or pass.
    if ev_info["only_not_executed_results"]:
        _add_limit("results_contain_only_not_executed_checks")
        out_not_exec: Dict[str, Any] = {
            "status": "NOT_PERFORMED",
            "claimed_status": "PASSED",
            "method": meth,
            "qualification": "NOT_PERFORMED",
            "independent": False,
            "verified": False,
            "evidence_supported": False,
            "verification_trust_boundary": "unverified_caller_claim",
            "subject": subj,
            "not_executed_count": ev_info["not_executed_count"],
            "limits": limits,
        }
        if claimed_ext:
            out_not_exec["claimed_externally_verified"] = True
        return out_not_exec

    if meth == "model_self_check":
        _add_limit("self_check_not_independent")
        return {
            "status": "PASSED",
            "method": meth,
            "qualification": "MODEL_SELF_CHECK",
            "independent": False,
            "verified": False,
            "self_checked": True,
            "evidence_supported": bool(has_check and has_evidence),
            "verification_trust_boundary": "model_self_reported",
            "subject": subj,
            "limits": limits,
        }

    if meth == "reported_unverifiable" or not (has_check and has_evidence):
        if not has_check:
            _add_limit("missing_identifiable_check")
        if not has_evidence:
            _add_limit("missing_supporting_evidence")
        _add_limit("claimed_method_not_corroborated")
        out_unv: Dict[str, Any] = {
            "status": "REPORTED_UNVERIFIABLE",
            "claimed_status": "PASSED",
            "method": meth,
            "qualification": "REPORTED_UNVERIFIABLE",
            "independent": False,
            "verified": False,
            "evidence_supported": False,
            "verification_trust_boundary": "unverified_caller_claim",
            "subject": subj,
            "limits": limits,
        }
        if claimed_ext:
            out_unv["claimed_externally_verified"] = True
        return out_unv

    is_attested = bool(verification_verifier is not None and verification_verifier(dict(tv_raw)))
    if is_attested:
        trust_boundary = "externally_attested"
    else:
        trust_boundary = "caller_supplied_evidence"
        _add_limit("verification_trust_boundary_caller_supplied")
        if claimed_ext:
            _add_limit("claimed_externally_verified_not_attested")
    out_ok: Dict[str, Any] = {
        "status": "PASSED",
        "method": meth,
        "qualification": f"{meth.upper()}_SUPPORTED",
        "independent": is_attested,
        "verified": True,
        "evidence_supported": True,
        "verification_trust_boundary": trust_boundary,
        "subject": subj,
        "limits": limits,
    }
    if claimed_ext:
        out_ok["claimed_externally_verified"] = True
    if _non_empty_str(tv_raw.get("verifier_id")):
        out_ok["verifier_id"] = tv_raw.get("verifier_id")
    if ev_info["passed_count"] or ev_info["failed_count"]:
        out_ok["passed_count"] = ev_info["passed_count"]
        out_ok["failed_count"] = ev_info["failed_count"]
    return out_ok


def _extract_execution_delivery_verification(
    exe_obj: Optional[Dict[str, Any]],
    closed_events: Optional[List[Dict[str, Any]]] = None,
    direct_payload: Optional[Dict[str, Any]] = None,
    *,
    verification_verifier: Optional[Callable[[Dict[str, Any]], bool]] = None,
) -> Tuple[str, str, Dict[str, Any], str]:
    """Extract separate execution_status, delivery_status, technical_verification, and output_status.

    Never infers completion from tool presence, delivery from output production, or technical
    verification pass from completion flags alone.
    """
    if exe_obj is None and closed_events is None and isinstance(direct_payload, dict):
        pl = direct_payload
        tv_summary = _evaluate_technical_verification(
            pl.get("technical_verification"), verification_verifier=verification_verifier
        )
        vr = pl.get("verification_results") if isinstance(pl.get("verification_results"), dict) else {}
        exec_st = str(pl.get("execution_status") or vr.get("execution_status") or "UNKNOWN")
        out_p = pl.get("output_produced") if "output_produced" in pl else vr.get("output_produced")
        deliv_st = str(pl.get("delivery_status") or "UNKNOWN")
        if out_p is False and deliv_st == "DELIVERED":
            deliv_st = "CONTRADICTORY"
        elif deliv_st == "UNKNOWN" and out_p is False:
            deliv_st = "NOT_PRODUCED"
        out_st = (
            "NOT_PRODUCED" if (out_p is False or deliv_st == "NOT_PRODUCED")
            else ("PRODUCED" if (out_p is True or deliv_st in {"DELIVERED", "PRODUCED_NOT_DELIVERED"})
                  else ("PARTIAL" if exec_st == "PARTIAL" and pl.get("executed_units") else "UNKNOWN"))
        )
        return exec_st, deliv_st, tv_summary, out_st

    timeline: List[Dict[str, Any]] = []
    if isinstance(exe_obj, dict):
        timeline.append({"event_type": "run.execution", "occurred_at": exe_obj.get("occurred_at"), "payload": exe_obj})
    for ce in (closed_events or []):
        timeline.append({"event_type": "run.closed", "occurred_at": ce.get("occurred_at"), "payload": ce.get("payload") or {}, "event_id": ce.get("event_id")})
    if isinstance(direct_payload, dict):
        timeline.append({"event_type": "run.closed", "occurred_at": direct_payload.get("occurred_at"), "payload": direct_payload})
    folded = _fold_run_r1_dimensions(timeline, verification_verifier=verification_verifier)
    return folded["execution_status"], folded["delivery_status"], folded["technical_verification"], folded["output_status"]


def _fold_run_r1_dimensions(
    timeline_events: List[Dict[str, Any]],
    *,
    verification_verifier: Optional[Callable[[Dict[str, Any]], bool]] = None,
) -> Dict[str, Any]:
    """Fold chronological non-retracted run.execution/run.closed events per delivery/artifact version."""
    exec_status = "UNKNOWN"
    output_status = "UNKNOWN"
    delivery_status = "UNKNOWN"
    output_produced_flag: Optional[bool] = None
    delivered_at: Optional[str] = None
    delivery_version = 1
    current_delivery_id: Optional[str] = None
    current_artifact_version: Optional[str] = None
    delivery_history: List[Dict[str, Any]] = []
    current_tv = _evaluate_technical_verification(None, verification_verifier=verification_verifier)
    verification_history: List[Dict[str, Any]] = []
    rectification_history: List[Dict[str, Any]] = []
    version_history: List[Dict[str, Any]] = []
    closed_event_contexts: List[Dict[str, Any]] = []
    contradictions: List[str] = []
    saw_correction = False
    version_identity_map: Dict[Tuple[Optional[str], Optional[str]], int] = {}
    ver_snapshots: Dict[int, Dict[str, Any]] = {}

    def _add_contradiction(code: str) -> None:
        if code not in contradictions:
            contradictions.append(code)

    def _sync_current_snapshot() -> None:
        snap = {
            "delivery_version": delivery_version,
            "delivery_id": current_delivery_id,
            "artifact_version": current_artifact_version,
            "execution_status": exec_status,
            "output_status": output_status,
            "delivery_status": delivery_status,
            "delivered_at": delivered_at,
            "technical_status": current_tv.get("status"),
            "technical_verified": bool(current_tv.get("verified")),
        }
        ver_snapshots[delivery_version] = snap
        if current_delivery_id is not None or current_artifact_version is not None:
            version_identity_map.setdefault((current_delivery_id, current_artifact_version), delivery_version)
            if current_artifact_version is not None:
                version_identity_map.setdefault((None, current_artifact_version), delivery_version)
            if current_delivery_id is not None and current_artifact_version is None:
                version_identity_map.setdefault((current_delivery_id, None), delivery_version)

    for ev in timeline_events:
        etype = ev.get("event_type") or ""
        ts = ev.get("occurred_at")
        pl = ev.get("payload") if isinstance(ev.get("payload"), dict) else {}
        vr = pl.get("verification_results") if isinstance(pl.get("verification_results"), dict) else {}

        rect = pl.get("rectification") if isinstance(pl.get("rectification"), dict) else None
        if rect and _non_empty_str(rect.get("reason")):
            rectification_history.append({
                "event_id": ev.get("event_id"),
                "occurred_at": ts,
                "reason": rect.get("reason"),
            })

        raw_did = str(pl["delivery_id"]).strip() if _non_empty_str(pl.get("delivery_id")) else None
        raw_aver = str(pl["artifact_version"]).strip() if _non_empty_str(pl.get("artifact_version")) else None
        has_delivery_signal = bool(
            _non_empty_str(pl.get("delivery_status"))
            or ("output_produced" in pl)
            or ("output_produced" in vr)
            or _non_empty_str(pl.get("execution_status"))
            or _non_empty_str(vr.get("execution_status"))
        )

        # Prior-version reference check: feedback targeting an earlier known version must not bump version or overwrite current version.
        matches_diff_id = (raw_did is not None and current_delivery_id is not None and raw_did != current_delivery_id)
        matches_diff_ver = (raw_aver is not None and current_artifact_version is not None and raw_aver != current_artifact_version)
        matched_prior_ver: Optional[int] = None
        if etype == "run.closed" and pl.get("new_delivery") is not True and (matches_diff_id or matches_diff_ver):
            cand_keys = [
                (raw_did if raw_did is not None else current_delivery_id, raw_aver),
                (raw_did, raw_aver),
                (None, raw_aver) if raw_aver is not None else None,
                (raw_did, None) if (raw_did is not None and raw_aver is None) else None,
            ]
            for ck in cand_keys:
                if ck is not None and ck in version_identity_map and version_identity_map[ck] < delivery_version:
                    matched_prior_ver = version_identity_map[ck]
                    break

        if matched_prior_ver is not None and not has_delivery_signal:
            prior_snap = ver_snapshots.get(matched_prior_ver, {})
            closed_event_contexts.append({
                "event_id": ev.get("event_id"),
                "delivery_version": matched_prior_ver,
                "delivery_id": raw_did or prior_snap.get("delivery_id"),
                "artifact_version": raw_aver or prior_snap.get("artifact_version"),
                "delivery_status": prior_snap.get("delivery_status") or "UNKNOWN",
                "delivered_at": prior_snap.get("delivered_at"),
                "technical_status": prior_snap.get("technical_status") or "UNAVAILABLE",
                "refers_to_prior_version": True,
            })
            out_val = str(pl.get("outcome") or "").upper()
            sigs = set(pl.get("behavioral_signals") or [])
            if out_val in {"MINOR_CORRECTION", "MAJOR_CORRECTION", "FAILED"} or "correction_requested" in sigs or "edited_part" in sigs:
                saw_correction = True
            continue

        cur_has_state = bool(
            delivery_history
            or output_status in {"PRODUCED", "PARTIAL", "NOT_PRODUCED"}
            or delivery_status != "UNKNOWN"
            or current_delivery_id is not None
            or current_artifact_version is not None
        )
        is_new_delivery = bool(
            pl.get("new_delivery") is True
            or matches_diff_ver
            or matches_diff_id
            or (saw_correction and cur_has_state and has_delivery_signal and etype == "run.execution")
        )
        if is_new_delivery:
            _sync_current_snapshot()
            if delivery_version not in [v["delivery_version"] for v in version_history]:
                version_history.append(ver_snapshots[delivery_version])
            delivery_version += 1
            current_delivery_id = raw_did if raw_did is not None else (current_delivery_id or f"v{delivery_version}")
            current_artifact_version = raw_aver
            exec_status = "UNKNOWN"
            output_status = "UNKNOWN"
            delivery_status = "UNKNOWN"
            delivered_at = None
            output_produced_flag = None
            if not isinstance(pl.get("technical_verification"), dict):
                current_tv = {
                    "status": "STALE_PRIOR_DELIVERY",
                    "method": "unavailable",
                    "qualification": "STALE_PRIOR_DELIVERY",
                    "independent": False,
                    "verified": False,
                    "evidence_supported": False,
                    "verification_trust_boundary": "stale_prior_delivery",
                    "subject": None,
                    "limits": ["verification_applies_to_previous_delivery_version"],
                    "prior_delivery_version": delivery_version - 1,
                    "delivery_version": delivery_version,
                    "delivery_id": current_delivery_id,
                    "artifact_version": current_artifact_version,
                }
        else:
            if raw_did is not None and current_delivery_id is None:
                current_delivery_id = raw_did
            if raw_aver is not None and current_artifact_version is None:
                current_artifact_version = raw_aver

        explicit_exec = pl.get("execution_status") or vr.get("execution_status")
        if _non_empty_str(explicit_exec):
            exec_status = str(explicit_exec).upper()

        has_explicit_op = "output_produced" in pl or "output_produced" in vr
        raw_op = pl.get("output_produced") if "output_produced" in pl else vr.get("output_produced")
        if rect is not None and "output_produced" in pl:
            output_produced_flag = raw_op if isinstance(raw_op, bool) else None
        elif isinstance(raw_op, bool):
            output_produced_flag = raw_op

        explicit_deliv = pl.get("delivery_status")
        if _non_empty_str(explicit_deliv):
            deliv_val = str(explicit_deliv).upper()
            if output_produced_flag is False and deliv_val == "DELIVERED" and not (rect is not None and has_explicit_op and raw_op is True):
                delivery_status = "CONTRADICTORY"
                _add_contradiction("output_not_produced_but_marked_delivered")
            else:
                delivery_status = deliv_val
                if deliv_val == "DELIVERED":
                    delivered_at = pl.get("delivered_at") or ts or delivered_at
                    did_eff = current_delivery_id or f"v{delivery_version}"
                    current_delivery_id = did_eff
                    delivery_history.append({
                        "delivery_version": delivery_version,
                        "delivery_id": did_eff,
                        "artifact_version": current_artifact_version,
                        "delivered_at": delivered_at,
                        "event_id": ev.get("event_id"),
                    })
                    if output_produced_flag is None:
                        output_produced_flag = True
                elif deliv_val == "PRODUCED_NOT_DELIVERED" and output_produced_flag is None:
                    output_produced_flag = True
                elif deliv_val == "NOT_PRODUCED":
                    output_produced_flag = False
        elif raw_op is False and delivery_status == "DELIVERED" and rect is None:
            delivery_status = "CONTRADICTORY"
            _add_contradiction("output_not_produced_but_marked_delivered")
        elif raw_op is False and delivery_status == "UNKNOWN":
            delivery_status = "NOT_PRODUCED"

        if output_produced_flag is False or delivery_status == "NOT_PRODUCED":
            output_status = "NOT_PRODUCED"
        elif output_produced_flag is True or delivery_status in {"DELIVERED", "PRODUCED_NOT_DELIVERED"}:
            output_status = "PRODUCED"
        elif exec_status == "PARTIAL" and isinstance(pl.get("executed_units"), list) and pl.get("executed_units"):
            output_status = "PARTIAL"

        if isinstance(pl.get("technical_verification"), dict):
            ev_tv = _evaluate_technical_verification(
                pl["technical_verification"], verification_verifier=verification_verifier
            )
            ev_tv["delivery_version"] = delivery_version
            ev_tv["delivery_id"] = current_delivery_id
            if current_artifact_version is not None:
                ev_tv["artifact_version"] = current_artifact_version
            prior_same_ver = [v for v in verification_history if v.get("delivery_version") == delivery_version]
            if rect is None and any(v.get("status") == "PASSED" for v in prior_same_ver) and ev_tv["status"] == "FAILED":
                _add_contradiction("contradictory_verification_on_same_delivery")
            verification_history.append({**ev_tv, "event_id": ev.get("event_id"), "occurred_at": ts})
            current_tv = ev_tv

        if current_tv.get("status") == "FAILED" and (exec_status == "COMPLETED" or str(pl.get("outcome") or "").upper() == "FIRST_PASS_ACCEPTED"):
            _add_contradiction("failed_verification_contradicts_positive_completion")

        if current_artifact_version is not None and isinstance(current_tv, dict):
            current_tv["artifact_version"] = current_artifact_version
        if isinstance(current_tv, dict):
            current_tv.setdefault("delivery_version", delivery_version)
            current_tv.setdefault("delivery_id", current_delivery_id)

        _sync_current_snapshot()
        if etype == "run.closed":
            closed_event_contexts.append({
                "event_id": ev.get("event_id"),
                "delivery_version": delivery_version,
                "delivery_id": current_delivery_id,
                "artifact_version": current_artifact_version,
                "delivery_status": delivery_status,
                "delivered_at": delivered_at,
                "technical_status": current_tv.get("status") or "UNAVAILABLE",
                "refers_to_prior_version": False,
            })
            out_val = str(pl.get("outcome") or "").upper()
            sigs = set(pl.get("behavioral_signals") or [])
            if out_val in {"MINOR_CORRECTION", "MAJOR_CORRECTION", "FAILED"} or "correction_requested" in sigs or "edited_part" in sigs:
                saw_correction = True

    _sync_current_snapshot()
    if delivery_version not in [v["delivery_version"] for v in version_history]:
        version_history.append(ver_snapshots[delivery_version])
    else:
        version_history = [ver_snapshots.get(v["delivery_version"], v) for v in version_history]

    return {
        "execution_status": exec_status,
        "output_status": output_status,
        "delivery_status": delivery_status,
        "delivered_at": delivered_at,
        "delivery_version": delivery_version,
        "current_delivery_id": current_delivery_id,
        "current_artifact_version": current_artifact_version,
        "version_history": version_history,
        "closed_event_contexts": closed_event_contexts,
        "delivery_history": delivery_history,
        "technical_verification": current_tv,
        "verification_history": verification_history,
        "rectification_history": rectification_history,
        "contradictions": contradictions,
    }


def _version_is_legacy(version: Optional[str]) -> bool:
    if not version or not isinstance(version, str):
        return False
    v = version.strip()
    return v.startswith(("0.1", "0.2", "0.3", "0.4", "0.5", "0.6", "0.7"))


def _eval_single_acceptance_event(
    *,
    outcome: Optional[str],
    payload: Optional[Dict[str, Any]],
    architect_version: Optional[str] = None,
    recon: Optional[Dict[str, Any]] = None,
    run_id: Optional[str] = None,
    delivery_status: Optional[str] = None,
    delivered_at: Optional[str] = None,
    delivery_id: Optional[str] = None,
    artifact_version: Optional[str] = None,
    technical_status: Optional[str] = None,
    has_prior_correction: bool = False,
    saw_earlier_positive: bool = False,
    all_signals_override: Optional[List[str]] = None,
    is_observation: bool = False,
    acceptance_verifier: Optional[Callable[[Dict[str, Any]], bool]] = None,
) -> Dict[str, Any]:
    """Evaluate trust boundary, preconditions, and acceptance classification for one payload."""
    pl = payload if isinstance(payload, dict) else {}
    eff_outcome = str(outcome or pl.get("outcome") or "PENDING").upper()
    acc_block = dict(pl.get("acceptance") or {}) if isinstance(pl.get("acceptance"), dict) else {}
    raw_prov = acc_block.get("provenance")
    confirmed_after_delivery = acc_block.get("confirmed_after_delivery")
    pertinent_to_result = acc_block.get("pertinent_to_result")
    prior_corr_flag = bool(acc_block.get("prior_correction_required"))
    limitation = acc_block.get("provenance_limitation")
    attested_by = acc_block.get("attested_by")
    source_ref = acc_block.get("source_ref")
    target_run_id = acc_block.get("target_run_id")
    target_delivery_id = acc_block.get("delivery_id")
    target_artifact_version = acc_block.get("artifact_version")
    confirmed_at = acc_block.get("confirmed_at")
    actor_type = acc_block.get("actor_type") or acc_block.get("compiled_by")

    ev_sigs = list(pl.get("behavioral_signals") or [])
    if pl.get("scope_extension") is True and "scope_extension_requested" not in ev_sigs:
        ev_sigs.append("scope_extension_requested")
    eval_sigs = list(all_signals_override) if all_signals_override is not None else ev_sigs

    total_prior_corr = bool(
        has_prior_correction
        or prior_corr_flag
        or ("correction_requested" in eval_sigs and eff_outcome == "FIRST_PASS_ACCEPTED")
    )
    first_pass_disqualified = bool(total_prior_corr and eff_outcome == "FIRST_PASS_ACCEPTED")
    if first_pass_disqualified:
        eff_outcome = "MINOR_CORRECTION"

    is_legacy = _version_is_legacy(architect_version) or (
        isinstance(recon, dict) and recon.get("status") == "HISTORICAL_UNVERIFIED" and not raw_prov
    )

    eff_deliv = delivery_status or pl.get("delivery_status")
    eff_tech = technical_status or (
        (pl.get("technical_verification") or {}).get("status")
        if isinstance(pl.get("technical_verification"), dict)
        else None
    )

    provenance = raw_prov or ("unverified_or_legacy" if is_legacy else "none")
    human_confirmed = False
    confirmed_first_pass = False
    provenance_verified = False
    trust_boundary = "none"
    reliability_tier = "NONE"
    acceptance_limits: List[str] = []

    def _add_limit(code: str) -> None:
        if code not in acceptance_limits:
            acceptance_limits.append(code)

    if eff_tech == "FAILED" and eff_outcome == "FIRST_PASS_ACCEPTED":
        _add_limit("failed_verification_contradicts_positive_completion")

    ev_sigs_set = set(ev_sigs)
    is_negative_ev = (
        eff_outcome in {"FAILED", "ABANDONED"}
        or "explicit_rejection" in ev_sigs_set
        or "explicitly_abandoned" in ev_sigs_set
    )
    if is_negative_ev:
        acc_status = "REJECTED"
        trust_boundary = "explicit_negative_feedback"
        reliability_tier = "NEGATIVE_FEEDBACK"
        if saw_earlier_positive:
            _add_limit("negative_feedback_after_positive_feedback")
    elif eff_outcome in {"PENDING", "OUTCOME_UNKNOWN"} and not acc_block:
        if "scope_extension_requested" in eval_sigs and raw_prov not in VERIFIED_HUMAN_PROVENANCES:
            acc_status = "BEHAVIORAL_EXTENSION_ONLY"
            trust_boundary = "behavioral_observation_only"
            reliability_tier = "BEHAVIORAL_OBSERVED"
        elif any(s in POSITIVE_BEHAVIORAL_SIGNALS for s in eval_sigs) and raw_prov not in VERIFIED_HUMAN_PROVENANCES:
            acc_status = "BEHAVIORAL_SIGNAL_ONLY"
            trust_boundary = "behavioral_observation_only"
            reliability_tier = "BEHAVIORAL_OBSERVED"
        else:
            acc_status = "NO_HUMAN_FEEDBACK"
            trust_boundary = "no_feedback"
            reliability_tier = "NO_HUMAN_FEEDBACK"
    elif eff_outcome in {"MINOR_CORRECTION", "MAJOR_CORRECTION", "FIRST_PASS_ACCEPTED"} or acc_block:
        has_delivery_contradiction = eff_deliv in {"NOT_PRODUCED", "PRODUCED_NOT_DELIVERED", "CONTRADICTORY"}
        has_timing_conflict = (
            confirmed_after_delivery is False
            or (bool(confirmed_at) and bool(delivered_at) and str(confirmed_at) < str(delivered_at))
        )
        has_target_mismatch = (
            (_non_empty_str(target_run_id) and _non_empty_str(run_id) and str(target_run_id) != str(run_id))
            or (
                _non_empty_str(target_delivery_id)
                and _non_empty_str(delivery_id)
                and str(target_delivery_id) != str(delivery_id)
                and not (_non_empty_str(artifact_version) and str(target_delivery_id) == str(artifact_version))
            )
            or (
                _non_empty_str(target_artifact_version)
                and _non_empty_str(artifact_version)
                and str(target_artifact_version) != str(artifact_version)
            )
        )
        is_model_compiled = str(actor_type or "").lower() == "model"

        if raw_prov is None and eff_outcome in {"MINOR_CORRECTION", "MAJOR_CORRECTION"}:
            acc_status = "CORRECTION_RECORDED"
            trust_boundary = "correction_logged"
            reliability_tier = "CORRECTION_RECORDED"
        elif raw_prov is None and is_legacy:
            acc_status = "HISTORICAL_UNVERIFIED_ACCEPTANCE"
            provenance = "unverified_or_legacy"
            trust_boundary = "legacy_event"
            reliability_tier = "HISTORICAL_UNVERIFIED"
            _add_limit("legacy_event_lacking_acceptance_provenance")
        elif raw_prov is None:
            acc_status = "UNSUBSTANTIATED_SELF_DECLARED"
            provenance = "unsubstantiated_self_declared"
            trust_boundary = "self_declared_without_provenance"
            reliability_tier = "SELF_DECLARED_UNVERIFIED"
            _add_limit("no_verified_human_confirmation_provenance")
        elif has_delivery_contradiction:
            acc_status = "ACCEPTANCE_CONTRADICTS_DELIVERY"
            trust_boundary = "delivery_contradiction"
            reliability_tier = "SELF_DECLARED_UNVERIFIED"
            _add_limit(f"delivery_status_{eff_deliv}_contradicts_acceptance")
        elif not is_observation and eff_deliv != "DELIVERED":
            acc_status = "ACCEPTANCE_CONTRADICTS_DELIVERY" if eff_deliv in {"NOT_PRODUCED", "PRODUCED_NOT_DELIVERED", "CONTRADICTORY"} else "UNSUBSTANTIATED_SELF_DECLARED"
            trust_boundary = "delivery_not_verified"
            reliability_tier = "SELF_DECLARED_UNVERIFIED"
            _add_limit("delivery_not_confirmed_delivered")
        elif has_timing_conflict:
            acc_status = "ACCEPTANCE_BEFORE_DELIVERY"
            trust_boundary = "timing_contradiction"
            reliability_tier = "SELF_DECLARED_UNVERIFIED"
            _add_limit("confirmation_not_after_delivery")
        elif has_target_mismatch:
            acc_status = "ACCEPTANCE_TARGET_MISMATCH"
            trust_boundary = "target_mismatch"
            reliability_tier = "SELF_DECLARED_UNVERIFIED"
            _add_limit("acceptance_target_run_or_delivery_mismatch")
        elif is_model_compiled:
            acc_status = "MODEL_REPORTED_UNVERIFIED"
            trust_boundary = "model_compiled_only"
            reliability_tier = "MODEL_REPORTED_UNVERIFIED"
            _add_limit("acceptance_compiled_by_model_only")
        elif raw_prov == "model_reported":
            acc_status = "MODEL_REPORTED_UNVERIFIED"
            trust_boundary = "model_reported_only"
            reliability_tier = "MODEL_REPORTED_UNVERIFIED"
            _add_limit("model_reported_only_not_externally_attested")
        elif raw_prov == "verifiable_source":
            if confirmed_after_delivery is not True:
                _add_limit("confirmed_after_delivery_not_true")
            if pertinent_to_result is not True:
                _add_limit("pertinent_to_result_not_true")
            if not _non_empty_str(source_ref):
                _add_limit("missing_source_ref")
            acc_status = "SOURCE_REFERENCED_UNVERIFIED" if (_non_empty_str(source_ref) and not acceptance_limits) else "MODEL_REPORTED_UNVERIFIED"
            trust_boundary = "source_referenced_only"
            reliability_tier = "SOURCE_REFERENCED_UNATTESTED" if acc_status == "SOURCE_REFERENCED_UNVERIFIED" else "SELF_DECLARED_UNVERIFIED"
        elif raw_prov in VERIFIED_HUMAN_PROVENANCES:
            if confirmed_after_delivery is not True:
                _add_limit("confirmed_after_delivery_not_true")
            if pertinent_to_result is not True:
                _add_limit("pertinent_to_result_not_true")
            if not _non_empty_str(attested_by):
                _add_limit("missing_attested_by")
            preconditions_ok = not (
                "confirmed_after_delivery_not_true" in acceptance_limits
                or "pertinent_to_result_not_true" in acceptance_limits
                or "missing_attested_by" in acceptance_limits
            )
            if not preconditions_ok:
                acc_status = "UNSUBSTANTIATED_SELF_DECLARED"
                trust_boundary = "incomplete_attestation_fields"
                reliability_tier = "SELF_DECLARED_UNVERIFIED"
            elif acceptance_verifier is not None:
                v_ctx = {
                    "run_id": run_id,
                    "outcome": eff_outcome,
                    "delivery_status": eff_deliv,
                    "delivered_at": delivered_at,
                    "delivery_id": delivery_id,
                    "artifact_version": artifact_version,
                    "acceptance": acc_block,
                    "is_observation": is_observation,
                }
                if bool(acceptance_verifier(v_ctx)):
                    provenance_verified = True
                    trust_boundary = "external_verifier_attested"
                    reliability_tier = "EXTERNALLY_ATTESTED"
                    if eff_outcome == "FIRST_PASS_ACCEPTED" and not total_prior_corr:
                        acc_status = "CONFIRMED_HUMAN_ACCEPTED"
                        human_confirmed = True
                        confirmed_first_pass = True
                    elif eff_outcome == "MINOR_CORRECTION":
                        acc_status = "CONFIRMED_AFTER_CORRECTION"
                        human_confirmed = True
                    else:
                        acc_status = "CORRECTION_RECORDED"
                else:
                    acc_status = "UNVERIFIED_ATTESTATION_CLAIM"
                    trust_boundary = "external_verifier_rejected"
                    reliability_tier = "MODEL_REPORTED_UNVERIFIED"
                    _add_limit("external_verifier_did_not_confirm_provenance")
            else:
                acc_status = "UNVERIFIED_ATTESTATION_CLAIM"
                trust_boundary = "no_independent_attestation_channel"
                reliability_tier = "MODEL_REPORTED_UNVERIFIED"
                _add_limit("no_independent_runtime_attestation_channel_available")
        else:
            acc_status = "UNSUBSTANTIATED_SELF_DECLARED"
            trust_boundary = "unsubstantiated_provenance"
            reliability_tier = "SELF_DECLARED_UNVERIFIED"
            _add_limit("unsupported_or_unverified_provenance")

        if not limitation and acceptance_limits:
            limitation = acceptance_limits[0]
    else:
        acc_status = "UNVERIFIED_OR_LEGACY"
        trust_boundary = "unknown"
        reliability_tier = "HISTORICAL_UNVERIFIED" if is_legacy else "UNVERIFIED"

    return {
        "effective_outcome": eff_outcome,
        "acceptance_status": acc_status,
        "provenance": provenance,
        "provenance_verified": provenance_verified,
        "trust_boundary": trust_boundary,
        "reliability_tier": reliability_tier,
        "human_acceptance_confirmed": human_confirmed,
        "confirmed_first_pass": confirmed_first_pass,
        "first_pass_disqualified": first_pass_disqualified,
        "has_prior_correction": total_prior_corr,
        "confirmed_after_delivery": confirmed_after_delivery,
        "pertinent_to_result": pertinent_to_result,
        "attested_by": attested_by,
        "source_ref": source_ref,
        "provenance_limitation": limitation,
        "acceptance_limits": acceptance_limits,
    }


def _evaluate_acceptance_state(
    *,
    outcome: Optional[str],
    architect_version: Optional[str] = None,
    closed_events: Optional[List[Dict[str, Any]]] = None,
    recon: Optional[Dict[str, Any]] = None,
    direct_payload: Optional[Dict[str, Any]] = None,
    run_id: Optional[str] = None,
    delivery_status: Optional[str] = None,
    delivered_at: Optional[str] = None,
    delivery_id: Optional[str] = None,
    current_delivery_version: int = 1,
    current_artifact_version: Optional[str] = None,
    closed_event_contexts: Optional[List[Dict[str, Any]]] = None,
    technical_status: Optional[str] = None,
    is_observation: bool = False,
    acceptance_verifier: Optional[Callable[[Dict[str, Any]], bool]] = None,
) -> Dict[str, Any]:
    """Fold chronological human feedback per delivery/artifact version without wiping confirmed acceptance."""
    closed_list = closed_events or []
    dp = direct_payload if isinstance(direct_payload, dict) else {}

    all_signals: List[str] = []
    seen_sig = set()
    sources = ([ce.get("payload", {}) for ce in closed_list] if closed_list else [dp])
    for src in sources:
        if isinstance(src, dict) and isinstance(src.get("behavioral_signals"), list):
            for s in src["behavioral_signals"]:
                if isinstance(s, str) and s in BEHAVIORAL_SIGNALS and s not in seen_sig:
                    all_signals.append(s)
                    seen_sig.add(s)
        if isinstance(src, dict) and src.get("scope_extension") is True and "scope_extension_requested" not in seen_sig:
            all_signals.append("scope_extension_requested")
            seen_sig.add("scope_extension_requested")

    history: List[Dict[str, Any]] = []
    for ce in closed_list:
        pl = ce.get("payload") or {}
        acc = pl.get("acceptance") if isinstance(pl.get("acceptance"), dict) else {}
        history.append({
            "event_id": ce.get("event_id"),
            "occurred_at": ce.get("occurred_at"),
            "outcome": str(pl.get("outcome") or "OUTCOME_UNKNOWN").upper(),
            "feedback_kind": pl.get("feedback_kind") or ("initial_close" if not history else "subsequent_feedback"),
            "acceptance_provenance": acc.get("provenance"),
            "behavioral_signals": list(pl.get("behavioral_signals") or []),
            "notes": pl.get("notes"),
        })

    initial_outcome = history[0]["outcome"] if history else (str(outcome).upper() if outcome else None)

    if not closed_list:
        single = _eval_single_acceptance_event(
            outcome=outcome,
            payload=dp,
            architect_version=architect_version,
            recon=recon,
            run_id=run_id,
            delivery_status=delivery_status,
            delivered_at=delivered_at,
            delivery_id=delivery_id,
            artifact_version=current_artifact_version,
            technical_status=technical_status,
            all_signals_override=all_signals,
            is_observation=is_observation,
            acceptance_verifier=acceptance_verifier,
        )
        return {
            **single,
            "initial_outcome": initial_outcome,
            "outcome_history": history,
            "behavioral_signals": all_signals,
            "accepted_by_event_id": None,
            "accepted_at": None,
            "prior_version_acceptances": [],
        }

    ctx_by_eid = {
        str(c["event_id"]): c
        for c in (closed_event_contexts or [])
        if isinstance(c, dict) and c.get("event_id")
    }
    sticky_confirmed_or_decided = {
        "CONFIRMED_HUMAN_ACCEPTED",
        "CONFIRMED_AFTER_CORRECTION",
        "REJECTED",
        "CORRECTION_RECORDED",
    }
    sticky_diagnostic_claims = {
        "UNVERIFIED_ATTESTATION_CLAIM",
        "MODEL_REPORTED_UNVERIFIED",
        "SOURCE_REFERENCED_UNVERIFIED",
        "ACCEPTANCE_CONTRADICTS_DELIVERY",
        "ACCEPTANCE_BEFORE_DELIVERY",
        "ACCEPTANCE_TARGET_MISMATCH",
        "HISTORICAL_UNVERIFIED_ACCEPTANCE",
    }

    current_state: Optional[Dict[str, Any]] = None
    prior_by_ver: Dict[int, Dict[str, Any]] = {}
    saw_correction_so_far = False
    saw_positive_so_far = False
    cum_signals_curr_ver: List[str] = []

    for idx, ce in enumerate(closed_list):
        eid = ce.get("event_id")
        pl = ce.get("payload") if isinstance(ce.get("payload"), dict) else {}
        ctx = ctx_by_eid.get(str(eid)) if (eid and str(eid) in ctx_by_eid) else (
            closed_event_contexts[idx] if (closed_event_contexts and idx < len(closed_event_contexts)) else {}
        )
        ev_ver = int(ctx.get("delivery_version") or current_delivery_version or 1)
        ev_deliv = ctx.get("delivery_status") or delivery_status or pl.get("delivery_status")
        ev_deliv_at = ctx.get("delivered_at") if ctx else delivered_at
        ev_did = ctx.get("delivery_id") if ctx else delivery_id
        ev_aver = ctx.get("artifact_version") if ctx else current_artifact_version
        ev_tech = ctx.get("technical_status") or technical_status or (
            (pl.get("technical_verification") or {}).get("status")
            if isinstance(pl.get("technical_verification"), dict)
            else None
        )
        is_prior_event = (ev_ver < current_delivery_version) or bool(ctx.get("refers_to_prior_version"))

        ev_out = str(pl.get("outcome") or "OUTCOME_UNKNOWN").upper()
        ev_sigs = list(pl.get("behavioral_signals") or [])
        if pl.get("scope_extension") is True and "scope_extension_requested" not in ev_sigs:
            ev_sigs.append("scope_extension_requested")
        ev_acc = pl.get("acceptance") if isinstance(pl.get("acceptance"), dict) and pl.get("acceptance") else {}

        ev_is_neg = (
            ev_out in {"FAILED", "ABANDONED"}
            or "explicit_rejection" in ev_sigs
            or "explicitly_abandoned" in ev_sigs
        )
        ev_is_corr = (
            ev_out in {"MINOR_CORRECTION", "MAJOR_CORRECTION"}
            or "correction_requested" in ev_sigs
            or "edited_part" in ev_sigs
            or bool(ev_acc.get("prior_correction_required"))
        )
        ev_has_acc_claim = (ev_out == "FIRST_PASS_ACCEPTED" or bool(ev_acc))

        if not is_prior_event:
            for s in ev_sigs:
                if isinstance(s, str) and s in BEHAVIORAL_SIGNALS and s not in cum_signals_curr_ver:
                    cum_signals_curr_ver.append(s)

        ev_eval = _eval_single_acceptance_event(
            outcome=ev_out,
            payload=pl,
            architect_version=architect_version,
            recon=recon,
            run_id=run_id,
            delivery_status=ev_deliv,
            delivered_at=ev_deliv_at,
            delivery_id=ev_did,
            artifact_version=ev_aver,
            technical_status=ev_tech,
            has_prior_correction=saw_correction_so_far,
            saw_earlier_positive=saw_positive_so_far,
            all_signals_override=cum_signals_curr_ver if not is_prior_event else ev_sigs,
            is_observation=is_observation,
            acceptance_verifier=acceptance_verifier,
        )

        if is_prior_event:
            if ev_eval["human_acceptance_confirmed"] or ev_has_acc_claim or ev_is_neg or ev_is_corr:
                prior_by_ver[ev_ver] = {
                    "delivery_version": ev_ver,
                    "delivery_id": ev_did,
                    "artifact_version": ev_aver,
                    "acceptance_status": ev_eval["acceptance_status"],
                    "human_acceptance_confirmed": bool(ev_eval["human_acceptance_confirmed"]),
                    "confirmed_first_pass": bool(ev_eval["confirmed_first_pass"]),
                    "provenance": ev_eval["provenance"],
                    "provenance_verified": bool(ev_eval["provenance_verified"]),
                    "attested_by": ev_eval["attested_by"],
                    "accepted_by_event_id": eid if ev_eval["human_acceptance_confirmed"] else None,
                    "accepted_at": ce.get("occurred_at") if ev_eval["human_acceptance_confirmed"] else None,
                }
        else:
            ev_rect = pl.get("rectification") if isinstance(pl.get("rectification"), dict) else None
            if ev_is_neg or ev_is_corr or ev_has_acc_claim:
                current_state = {
                    **ev_eval,
                    "accepted_by_event_id": eid if ev_eval["human_acceptance_confirmed"] else None,
                    "accepted_at": ce.get("occurred_at") if ev_eval["human_acceptance_confirmed"] else None,
                }
            elif ev_rect and (
                str(pl.get("delivery_status") or "").upper() in {"NOT_PRODUCED", "PRODUCED_NOT_DELIVERED", "CONTRADICTORY"}
                or bool(ev_rect.get("supersedes_acceptance"))
            ):
                if current_state and current_state.get("human_acceptance_confirmed"):
                    current_state = {
                        **ev_eval,
                        "acceptance_status": "ACCEPTANCE_CONTRADICTS_DELIVERY"
                        if str(pl.get("delivery_status") or "").upper() in {"NOT_PRODUCED", "PRODUCED_NOT_DELIVERED", "CONTRADICTORY"}
                        else ev_eval["acceptance_status"],
                        "human_acceptance_confirmed": False,
                        "confirmed_first_pass": False,
                        "provenance_verified": False,
                        "accepted_by_event_id": None,
                        "accepted_at": None,
                    }
            else:
                # Neutral / behavioral enrichment (e.g. OUTCOME_UNKNOWN + used_as_base / scope_extension / notes).
                cur_acc_st = current_state.get("acceptance_status") if current_state is not None else None
                if cur_acc_st in sticky_confirmed_or_decided or (
                    cur_acc_st in sticky_diagnostic_claims and "scope_extension_requested" not in ev_sigs
                ):
                    # Preserve confirmed acceptance (or explicit rejection/correction/unverified-claim) intact.
                    pass
                else:
                    current_state = {
                        **ev_eval,
                        "accepted_by_event_id": None,
                        "accepted_at": None,
                    }

        if ev_is_corr or ev_out == "FAILED":
            saw_correction_so_far = True
        if ev_eval["human_acceptance_confirmed"] or ev_out == "FIRST_PASS_ACCEPTED" or bool(set(ev_sigs) & POSITIVE_BEHAVIORAL_SIGNALS):
            saw_positive_so_far = True

    if current_state is None:
        current_state = _eval_single_acceptance_event(
            outcome="OUTCOME_UNKNOWN",
            payload={},
            architect_version=architect_version,
            recon=recon,
            run_id=run_id,
            delivery_status=delivery_status,
            delivered_at=delivered_at,
            delivery_id=delivery_id,
            artifact_version=current_artifact_version,
            technical_status=technical_status,
            has_prior_correction=saw_correction_so_far,
            saw_earlier_positive=saw_positive_so_far,
            all_signals_override=cum_signals_curr_ver,
            is_observation=is_observation,
            acceptance_verifier=acceptance_verifier,
        )
        current_state["accepted_by_event_id"] = None
        current_state["accepted_at"] = None

    return {
        **current_state,
        "initial_outcome": initial_outcome,
        "outcome_history": history,
        "behavioral_signals": all_signals,
        "prior_version_acceptances": [prior_by_ver[k] for k in sorted(prior_by_ver)],
    }


def _is_non_negative_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0


def _is_non_negative_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _validate_units_dict(block: Any, prefix: str, errors: List[str]) -> None:
    if block is None:
        return
    if not isinstance(block, dict):
        errors.append(f"{prefix} must be an object")
        return
    for field in QUANT_INT_FIELDS:
        val = block.get(field)
        if val is not None and not _is_non_negative_int(val):
            errors.append(f"{prefix}.{field} must be a non-negative integer")
    lu = block.get("logical_units")
    uu = block.get("unique_units")
    if _is_non_negative_int(lu) and _is_non_negative_int(uu) and uu > lu:
        errors.append(f"{prefix}.unique_units cannot exceed logical_units")


def _parse_utc_dt(value: Any) -> Optional[datetime]:
    if not _is_utc_timestamp(value):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _is_lesson_superseded(item: Dict[str, Any]) -> bool:
    if not isinstance(item, dict):
        return False
    out = str(item.get("outcome") or "").upper()
    if out in SUPERSEDED_LESSON_OUTCOMES:
        return True
    metrics = item.get("metrics")
    if isinstance(metrics, dict):
        if metrics.get("superseded") is True or _non_empty_str(metrics.get("superseded_by")):
            return True
        mst = str(metrics.get("status") or "").strip().lower()
        if mst in {"superseded", "obsolete", "stale", "revoked"}:
            return True
    return False


def _validate_telemetry_block(block: Any, prefix: str, errors: List[str]) -> None:
    if block is None:
        return
    if not isinstance(block, dict):
        errors.append(f"{prefix} must be an object")
        return
    ms = block.get("measurement_status")
    if ms is not None and ms not in MEASUREMENT_STATUSES:
        errors.append(f"{prefix}.measurement_status must be one of {sorted(MEASUREMENT_STATUSES)}")
    num_fields = (
        "elapsed_wall_s",
        "active_human_s",
        "input_tokens",
        "cached_input_tokens",
        "uncached_input_tokens",
        "output_tokens",
        "reasoning_output_tokens",
        "monetary_cost",
    )
    for field in num_fields:
        val = block.get(field)
        if val is not None and not _is_non_negative_number(val):
            errors.append(f"{prefix}.{field} must be null or a non-negative number")
    mcost = block.get("monetary_cost")
    if mcost is not None and _is_non_negative_number(mcost) and mcost > 0 and block.get("tariff_verified") is not True:
        errors.append(f"{prefix}.monetary_cost requires tariff_verified=true")
    conv = block.get("convention")
    if conv == "codex_cached_included_in_input":
        inp = block.get("input_tokens")
        cached = block.get("cached_input_tokens")
        uncached = block.get("uncached_input_tokens")
        if _is_non_negative_number(inp) and _is_non_negative_number(cached) and cached > inp:
            errors.append(f"{prefix}.cached_input_tokens cannot exceed input_tokens under codex_cached_included_in_input")
        if _is_non_negative_number(inp) and _is_non_negative_number(uncached) and uncached > inp:
            errors.append(f"{prefix}.uncached_input_tokens cannot exceed input_tokens under codex_cached_included_in_input")
    if conv in STRICT_REASONING_IN_OUTPUT_CONVENTIONS:
        out = block.get("output_tokens")
        reasoning = block.get("reasoning_output_tokens")
        if _is_non_negative_number(out) and _is_non_negative_number(reasoning) and reasoning > out:
            errors.append(f"{prefix}.reasoning_output_tokens cannot exceed output_tokens under {conv}")


def _validate_resource_or_effort_spec(
    spec: Any,
    kind: str,
    prefix: str,
    errors: List[str],
    *,
    is_execution: bool = False,
) -> None:
    if not isinstance(spec, dict):
        errors.append(f"{prefix} must be an object")
        return
    base_vals = RESOURCE_CLASSES if kind == "resource" else EFFORT_LEVELS
    sel_vals = RESOURCE_SELECTABLE_VALUES if kind == "resource" else EFFORT_SELECTABLE_VALUES
    if is_execution:
        used = spec.get("used")
        sm = spec.get("selection_mode")
        obs = spec.get("observability")
        if used not in sel_vals:
            errors.append(f"{prefix}.used must be one of {sorted(sel_vals)}")
        if sm not in SELECTION_MODES:
            errors.append(f"{prefix}.selection_mode must be one of {sorted(SELECTION_MODES)}")
        if obs not in MEASUREMENT_STATUSES:
            errors.append(f"{prefix}.observability must be one of {sorted(MEASUREMENT_STATUSES)}")
        if used == "unavailable":
            if obs is not None and obs != "UNAVAILABLE":
                errors.append(f"{prefix}.observability must be UNAVAILABLE when used is 'unavailable'")
            if sm == "deliberate":
                errors.append(f"{prefix}.selection_mode cannot be deliberate when used is 'unavailable'")
        if kind == "effort" and used == "inherited" and sm == "deliberate":
            errors.append(f"{prefix}.selection_mode cannot be deliberate when effort used is 'inherited'")
        return

    rec = spec.get("recommended")
    sel = spec.get("selectable")
    sm = spec.get("selection_mode")
    cb = spec.get("capability_basis")
    if rec not in base_vals:
        errors.append(f"{prefix}.recommended must be one of {sorted(base_vals)}")
    if sel not in sel_vals:
        errors.append(f"{prefix}.selectable must be one of {sorted(sel_vals)}")
    if sm not in SELECTION_MODES:
        errors.append(f"{prefix}.selection_mode must be one of {sorted(SELECTION_MODES)}")
    if cb is not None and cb not in CAPABILITY_BASIS_VALUES:
        errors.append(f"{prefix}.capability_basis must be one of {sorted(CAPABILITY_BASIS_VALUES)}")
    for sk in ("resource_id", "limitation"):
        if spec.get(sk) is not None and not _non_empty_str(spec[sk]):
            errors.append(f"{prefix}.{sk} must be a non-empty string when present")
    if sel == "unavailable" and sm == "deliberate":
        errors.append(f"{prefix}.selection_mode cannot be deliberate when selectable is 'unavailable'")
    if kind == "effort":
        if sel == "inherited" and sm == "deliberate":
            errors.append(f"{prefix}.selection_mode cannot be deliberate when selectable effort is 'inherited'")
        if rec == "inherited" and sm == "deliberate":
            errors.append(f"{prefix}.selection_mode cannot be deliberate when recommended effort is 'inherited'")


def _validate_strategy_budget(budget: Any, prefix: str, errors: List[str]) -> None:
    if budget is None:
        return
    if not isinstance(budget, dict):
        errors.append(f"{prefix} must be an object")
        return
    if budget.get("direct_estimate") not in QUALITATIVE_LEVELS:
        errors.append(f"{prefix}.direct_estimate must be one of {sorted(QUALITATIVE_LEVELS)}")
    if budget.get("verification_integration_estimate") not in QUALITATIVE_LEVELS:
        errors.append(f"{prefix}.verification_integration_estimate must be one of {sorted(QUALITATIVE_LEVELS)}")
    if not _non_empty_str(budget.get("rationale")):
        errors.append(f"{prefix}.rationale must be a non-empty string")
    if budget.get("rework_risk") is not None and budget.get("rework_risk") not in QUALITATIVE_LEVELS:
        errors.append(f"{prefix}.rework_risk must be one of {sorted(QUALITATIVE_LEVELS)}")
    qstat = budget.get("quantitative_estimate_status")
    if qstat is not None and qstat not in MEASUREMENT_STATUSES:
        errors.append(f"{prefix}.quantitative_estimate_status must be one of {sorted(MEASUREMENT_STATUSES)}")
    for bf in ("verification_equals_execution", "context_reduction_considered", "native_orchestrator_used",
               "alternatives_evaluated", "tariff_verified"):
        if bf in budget and budget[bf] is not None and not isinstance(budget[bf], bool):
            errors.append(f"{prefix}.{bf} must be boolean")
    mcost = budget.get("monetary_cost")
    if mcost is not None:
        if not _is_non_negative_number(mcost):
            errors.append(f"{prefix}.monetary_cost must be null or a non-negative number")
        elif mcost > 0 and budget.get("tariff_verified") is not True:
            errors.append(f"{prefix}.monetary_cost requires tariff_verified=true")
    ku = budget.get("key_uncertainties")
    if ku is not None:
        if isinstance(ku, str):
            if not _non_empty_str(ku):
                errors.append(f"{prefix}.key_uncertainties must be non-empty")
        elif not isinstance(ku, list) or not all(_non_empty_str(x) for x in ku):
            errors.append(f"{prefix}.key_uncertainties must be a non-empty string or list of non-empty strings")
    if budget.get("blocker_reason") is not None and not _non_empty_str(budget.get("blocker_reason")):
        errors.append(f"{prefix}.blocker_reason must be a non-empty string")
    if budget.get("aggregation_factors") is not None and not isinstance(budget.get("aggregation_factors"), dict):
        errors.append(f"{prefix}.aggregation_factors must be an object")

    ba = budget.get("best_alternative")
    if ba is not None:
        if not isinstance(ba, dict):
            errors.append(f"{prefix}.best_alternative must be an object")
        else:
            alt_strat = ba.get("strategy")
            if alt_strat not in (EXECUTION_STRATEGIES | {"NONE"}):
                errors.append(f"{prefix}.best_alternative.strategy must be one of {sorted(EXECUTION_STRATEGIES | {'NONE'})}")
            if alt_strat != "NONE" and ba.get("estimate") not in QUALITATIVE_LEVELS:
                errors.append(f"{prefix}.best_alternative.estimate must be one of {sorted(QUALITATIVE_LEVELS)}")
            for bf in ("selectable", "adequate_quality"):
                if bf in ba and ba[bf] is not None and not isinstance(ba[bf], bool):
                    errors.append(f"{prefix}.best_alternative.{bf} must be boolean")

    dec = budget.get("decision")
    if not isinstance(dec, dict):
        errors.append(f"{prefix}.decision must be an object with all 5 dimensions")
        return
    strat = dec.get("strategy")
    if strat not in EXECUTION_STRATEGIES:
        errors.append(f"{prefix}.decision.strategy must be one of {sorted(EXECUTION_STRATEGIES)}")
    _validate_resource_or_effort_spec(dec.get("resource"), "resource", f"{prefix}.decision.resource", errors, is_execution=False)
    _validate_resource_or_effort_spec(dec.get("effort"), "effort", f"{prefix}.decision.effort", errors, is_execution=False)
    if dec.get("aggregation") not in AGGREGATION_MODES:
        errors.append(f"{prefix}.decision.aggregation must be one of {sorted(AGGREGATION_MODES)}")
    if dec.get("verification") not in VERIFICATION_MODES:
        errors.append(f"{prefix}.decision.verification must be one of {sorted(VERIFICATION_MODES)}")

    res = dec.get("resource") if isinstance(dec.get("resource"), dict) else None
    if strat in EXECUTION_STRATEGIES and res is not None:
        rec_res = res.get("recommended")
        sel_res = res.get("selectable")
        cb = res.get("capability_basis")
        if strat == "DETERMINISTIC":
            if rec_res != "tool" or sel_res != "tool":
                errors.append(f"{prefix}: DETERMINISTIC strategy requires resource recommended='tool' and selectable='tool'")
            if not isinstance(ba, dict) or ba.get("selectable") is False or ba.get("adequate_quality") is False:
                errors.append(f"{prefix}: DETERMINISTIC strategy requires best_alternative with selectable!=false and adequate_quality!=false")
        elif strat == "DIRECT":
            if rec_res == "tool":
                errors.append(f"{prefix}: DIRECT strategy cannot recommend resource 'tool'")
            if sel_res == "unavailable":
                errors.append(f"{prefix}: DIRECT strategy cannot have selectable='unavailable'")
        elif strat == "DELEGATE":
            if sel_res == "unavailable":
                errors.append(f"{prefix}: DELEGATE strategy cannot have resource selectable='unavailable'")
            if rec_res == "tool":
                errors.append(f"{prefix}: DELEGATE strategy cannot recommend resource 'tool'")
            if budget.get("verification_equals_execution") is True:
                errors.append(f"{prefix}: DELEGATE strategy excluded when verification_equals_execution is true (B4)")
            if cb in {"unverified", "unavailable"}:
                errors.append(f"{prefix}: DELEGATE strategy requires verified or profiled resource capability_basis, got {cb!r}")
            if not isinstance(ba, dict) or ba.get("selectable") is not True or ba.get("adequate_quality") is not True:
                errors.append(f"{prefix}: DELEGATE strategy requires best_alternative with selectable=true and adequate_quality=true")
        elif strat == "BLOCKED":
            if not _non_empty_str(budget.get("blocker_reason")) and sel_res != "unavailable":
                errors.append(f"{prefix}: BLOCKED strategy requires blocker_reason or resource selectable='unavailable'")


def _validate_budget_timing(timing: Any, event_occurred_at: Optional[str], prefix: str, errors: List[str]) -> None:
    if timing is None:
        return
    if not isinstance(timing, dict):
        errors.append(f"{prefix} must be an object")
        return
    mode = timing.get("recording_mode")
    if mode not in BUDGET_TIMING_MODES:
        errors.append(f"{prefix}.recording_mode must be one of {sorted(BUDGET_TIMING_MODES)}")
    decided_at = timing.get("decided_at")
    recorded_at = timing.get("recorded_at")
    if decided_at is not None and not _is_utc_timestamp(decided_at):
        errors.append(f"{prefix}.decided_at must be a UTC timestamp")
    if recorded_at is not None and not _is_utc_timestamp(recorded_at):
        errors.append(f"{prefix}.recorded_at must be a UTC timestamp")
    before = timing.get("before_onerous_work")
    if before is not None and not isinstance(before, bool):
        errors.append(f"{prefix}.before_onerous_work must be boolean")
    if mode == "pre_execution" and before is False:
        errors.append(f"{prefix}: pre_execution recording_mode cannot have before_onerous_work=false")
    if mode == "retrospective" and before is True:
        errors.append(f"{prefix}: retrospective recording_mode cannot have before_onerous_work=true")
    if mode == "deferred_recording":
        if not _is_utc_timestamp(decided_at):
            errors.append(f"{prefix}: deferred_recording requires valid UTC decided_at")
        if not _non_empty_str(timing.get("reason_if_deferred")):
            errors.append(f"{prefix}: deferred_recording requires non-empty reason_if_deferred")
    dec_dt = _parse_utc_dt(decided_at)
    rec_dt = _parse_utc_dt(recorded_at)
    ev_dt = _parse_utc_dt(event_occurred_at)
    if dec_dt is not None and rec_dt is not None and dec_dt > rec_dt:
        errors.append(f"{prefix}: decided_at cannot be later than recorded_at")
    if dec_dt is not None and ev_dt is not None and dec_dt > ev_dt:
        errors.append(f"{prefix}: decided_at cannot be later than event occurred_at")
    if rec_dt is not None and ev_dt is not None and rec_dt > ev_dt:
        errors.append(f"{prefix}: recorded_at cannot be later than event occurred_at")


def _validate_prior_lessons_consulted(items: Any, prefix: str, errors: List[str]) -> None:
    if items is None:
        return
    if not isinstance(items, list):
        errors.append(f"{prefix} must be a list")
        return
    for idx, item in enumerate(items):
        ip = f"{prefix}[{idx}]"
        if not isinstance(item, dict):
            errors.append(f"{ip} must be an object")
            continue
        if not _non_empty_str(item.get("lesson_id")):
            errors.append(f"{ip}.lesson_id must be a non-empty string")
        eff = item.get("effect")
        if eff not in PRIOR_LESSON_EFFECTS:
            errors.append(f"{ip}.effect must be one of {sorted(PRIOR_LESSON_EFFECTS)}")
        seid = item.get("source_event_id")
        if seid is not None and not (isinstance(seid, str) and ULID_RE.match(seid)):
            errors.append(f"{ip}.source_event_id must be a valid ULID when present")
        affected = item.get("affected_step_ids")
        if affected is not None and (not isinstance(affected, list) or not all(_non_empty_str(s) for s in affected)):
            errors.append(f"{ip}.affected_step_ids must be a list of non-empty strings")


def _validate_strategy_outcome(outcome: Any, prefix: str, errors: List[str]) -> None:
    if outcome is None:
        return
    if not isinstance(outcome, dict):
        errors.append(f"{prefix} must be an object")
        return
    strat = outcome.get("actual_strategy")
    if strat not in EXECUTION_STRATEGIES:
        errors.append(f"{prefix}.actual_strategy must be one of {sorted(EXECUTION_STRATEGIES)}")
    usability = outcome.get("result_usability")
    if usability not in RESULT_USABILITY_VALUES:
        errors.append(f"{prefix}.result_usability must be one of {sorted(RESULT_USABILITY_VALUES)}")
    repeat = outcome.get("repeat_choice")
    if repeat not in REPEATABILITY_VERDICTS:
        errors.append(f"{prefix}.repeat_choice must be one of {sorted(REPEATABILITY_VERDICTS)}")
    if outcome.get("resource") is not None:
        _validate_resource_or_effort_spec(outcome.get("resource"), "resource", f"{prefix}.resource", errors, is_execution=True)
    if outcome.get("effort") is not None:
        _validate_resource_or_effort_spec(outcome.get("effort"), "effort", f"{prefix}.effort", errors, is_execution=True)
    if outcome.get("actual_aggregation") is not None and outcome.get("actual_aggregation") not in AGGREGATION_MODES:
        errors.append(f"{prefix}.actual_aggregation must be one of {sorted(AGGREGATION_MODES)}")
    if outcome.get("actual_verification") is not None and outcome.get("actual_verification") not in VERIFICATION_MODES:
        errors.append(f"{prefix}.actual_verification must be one of {sorted(VERIFICATION_MODES)}")
    if outcome.get("integration_cost") is not None and outcome.get("integration_cost") not in INTEGRATION_COST_LEVELS:
        errors.append(f"{prefix}.integration_cost must be one of {sorted(INTEGRATION_COST_LEVELS)}")
    for bf in ("rework_performed", "returned_to_direct"):
        if bf in outcome and outcome[bf] is not None and not isinstance(outcome[bf], bool):
            errors.append(f"{prefix}.{bf} must be boolean")
    rscope = outcome.get("rework_scope")
    if rscope is not None and rscope not in REWORK_SCOPES:
        errors.append(f"{prefix}.rework_scope must be one of {sorted(REWORK_SCOPES)}")
    vp = outcome.get("verification_performed")
    if vp is not None:
        if not isinstance(vp, dict):
            errors.append(f"{prefix}.verification_performed must be an object")
        else:
            if vp.get("mode") is not None and vp.get("mode") not in (VERIFICATION_MODES | {"none"}):
                errors.append(f"{prefix}.verification_performed.mode must be one of {sorted(VERIFICATION_MODES | {'none'})}")
            if vp.get("status") is not None and vp.get("status") not in TECHNICAL_VERIFICATION_STATUSES:
                errors.append(f"{prefix}.verification_performed.status must be one of {sorted(TECHNICAL_VERIFICATION_STATUSES)}")
    if rscope in {"partial", "full"} and outcome.get("rework_performed") is False:
        errors.append(f"{prefix}: rework_scope {rscope!r} contradicts rework_performed=false")
    if rscope == "none" and outcome.get("rework_performed") is True:
        errors.append(f"{prefix}: rework_scope 'none' contradicts rework_performed=true")
    res_used = (outcome.get("resource") or {}).get("used") if isinstance(outcome.get("resource"), dict) else None
    if strat == "DETERMINISTIC" and res_used not in {"tool", "unavailable", None}:
        errors.append(f"{prefix}: DETERMINISTIC actual_strategy cannot report resource.used={res_used!r}")
    if strat == "DIRECT" and res_used == "tool":
        errors.append(f"{prefix}: DIRECT actual_strategy cannot report resource.used='tool'")
    if usability == "unusable" and repeat == "yes":
        errors.append(f"{prefix}: result_usability='unusable' contradicts repeat_choice='yes'")


def _validate_economic_comparison(ec: Any, prefix: str, errors: List[str]) -> None:
    if ec is None:
        return
    if not isinstance(ec, dict):
        errors.append(f"{prefix} must be an object")
        return
    scs = ec.get("savings_claim_status")
    if scs is not None and scs not in MEASUREMENT_STATUSES:
        errors.append(f"{prefix}.savings_claim_status must be one of {sorted(MEASUREMENT_STATUSES)}")
    for bf in ("has_direct_measured_baseline", "monetary_tariff_verified", "comparable_conditions",
               "quality_equivalent_verified", "overhead_included"):
        if bf in ec and ec[bf] is not None and not isinstance(ec[bf], bool):
            errors.append(f"{prefix}.{bf} must be boolean")
    for nf in ("baseline_value", "observed_value"):
        val = ec.get(nf)
        if val is not None and not _is_non_negative_number(val):
            errors.append(f"{prefix}.{nf} must be a non-negative number")
    for sf in ("metric_unit", "data_source", "comparison_scope"):
        if sf in ec and ec[sf] is not None and not _non_empty_str(ec[sf]):
            errors.append(f"{prefix}.{sf} must be a non-empty string")
    munit = str(ec.get("metric_unit") or "").strip().lower()
    if munit in MONETARY_METRIC_UNITS and ec.get("monetary_tariff_verified") is not True:
        errors.append(f"{prefix}: monetary metric_unit {ec.get('metric_unit')!r} requires monetary_tariff_verified=true")
    if scs == "MEASURED":
        if ec.get("has_direct_measured_baseline") is not True:
            errors.append(f"{prefix}: savings_claim_status='MEASURED' requires has_direct_measured_baseline=true")
        if munit in DURATION_ONLY_METRIC_UNITS:
            errors.append(f"{prefix}: duration-only metric_unit {ec.get('metric_unit')!r} cannot support savings_claim_status='MEASURED'")


def _validate_missed_opportunities(items: Any, prefix: str, errors: List[str]) -> None:
    if items is None:
        return
    if not isinstance(items, list):
        errors.append(f"{prefix} must be a list")
        return
    for idx, item in enumerate(items):
        ip = f"{prefix}[{idx}]"
        if not isinstance(item, dict):
            errors.append(f"{ip} must be an object")
            continue
        if not _non_empty_str(item.get("step_id")):
            errors.append(f"{ip}.step_id must be a non-empty string")
        c_strat = item.get("chosen_strategy")
        a_strat = item.get("alternative_strategy")
        if c_strat not in EXECUTION_STRATEGIES:
            errors.append(f"{ip}.chosen_strategy must be one of {sorted(EXECUTION_STRATEGIES)}")
        if a_strat not in EXECUTION_STRATEGIES:
            errors.append(f"{ip}.alternative_strategy must be one of {sorted(EXECUTION_STRATEGIES)}")
        if item.get("alternative_resource") is not None and item.get("alternative_resource") not in RESOURCE_CLASSES:
            errors.append(f"{ip}.alternative_resource must be one of {sorted(RESOURCE_CLASSES)}")
        if item.get("alternative_effort") is not None and item.get("alternative_effort") not in EFFORT_LEVELS:
            errors.append(f"{ip}.alternative_effort must be one of {sorted(EFFORT_LEVELS)}")
        if (
            c_strat in EXECUTION_STRATEGIES
            and a_strat == c_strat
            and item.get("alternative_resource") is None
            and item.get("alternative_effort") is None
        ):
            errors.append(f"{ip}: alternative must differ by strategy, resource, or effort")
        for bf in ("alternative_selectable", "alternative_adequate_quality", "net_convenient_after_overhead"):
            if not isinstance(item.get(bf), bool):
                errors.append(f"{ip}.{bf} must be boolean")
        emode = item.get("evidence_mode")
        if emode not in MISSED_OPPORTUNITY_MODES:
            errors.append(f"{ip}.evidence_mode must be one of {sorted(MISSED_OPPORTUNITY_MODES)}")
        status = item.get("status")
        if status is not None and status not in MISSED_OPPORTUNITY_STATUSES:
            errors.append(f"{ip}.status must be one of {sorted(MISSED_OPPORTUNITY_STATUSES)}")
        if emode in {"known_test_alternative", "verified_comparative_evidence"}:
            if status in {None, "RECORDED"}:
                if not (
                    item.get("alternative_selectable") is True
                    and item.get("alternative_adequate_quality") is True
                    and item.get("net_convenient_after_overhead") is True
                ):
                    errors.append(f"{ip}: RECORDED missed opportunity requires selectable, adequate_quality, and net_convenient_after_overhead all true")
                if emode == "verified_comparative_evidence" and not _non_empty_str(item.get("evidence")):
                    errors.append(f"{ip}: verified_comparative_evidence requires non-empty evidence")
        elif emode == "hypothetical_only":
            if status == "RECORDED":
                errors.append(f"{ip}: hypothetical_only cannot use status='RECORDED' (use 'HYPOTHESIS')")
        elif emode == "insufficient_information":
            if status in {"RECORDED", "HYPOTHESIS"}:
                errors.append(f"{ip}: insufficient_information cannot use status={status!r} (use 'NOT_EVALUATED')")
            for sf in ("estimated_savings", "monetary_savings"):
                if item.get(sf) is not None and _is_non_negative_number(item.get(sf)):
                    errors.append(f"{ip}: insufficient_information cannot report numeric {sf}")


def _validate_080_payload_semantics(
    etype: str,
    payload: Dict[str, Any],
    *,
    event_occurred_at: Optional[str] = None,
) -> List[str]:
    """Validate optional 0.8.0 semantic fields without rejecting legacy 0.6.x/0.7.x events."""
    errors: List[str] = []
    if etype == "run.recommended":
        level = payload.get("reconciliation_level")
        if level is not None and level not in RECONCILIATION_LEVELS:
            errors.append(f"payload.reconciliation_level must be one of {sorted(RECONCILIATION_LEVELS)}")
        if "budget_timing" in payload:
            _validate_budget_timing(payload.get("budget_timing"), event_occurred_at, "payload.budget_timing", errors)
        if "prior_lessons_consulted" in payload:
            _validate_prior_lessons_consulted(payload.get("prior_lessons_consulted"), "payload.prior_lessons_consulted", errors)
        steps = payload.get("planned_steps")
        if steps is not None:
            if not isinstance(steps, list):
                errors.append("payload.planned_steps must be a list")
            else:
                seen_steps = set()
                for idx, step in enumerate(steps):
                    if not isinstance(step, dict) or not _non_empty_str(step.get("step_id")):
                        errors.append(f"payload.planned_steps[{idx}] requires non-empty step_id")
                        continue
                    sid = step["step_id"]
                    if sid in seen_steps:
                        errors.append(f"duplicate planned step_id: {sid}")
                    seen_steps.add(sid)
                    _validate_units_dict(step.get("planned_units"), f"payload.planned_steps[{idx}].planned_units", errors)
                    if "strategy_budget" in step:
                        _validate_strategy_budget(step.get("strategy_budget"), f"payload.planned_steps[{idx}].strategy_budget", errors)
        if level == "STEP_RECONCILED":
            if not _non_empty_str(payload.get("plan_id")):
                errors.append("STEP_RECONCILED run.recommended requires non-empty payload.plan_id")
            if not isinstance(steps, list) or not steps:
                errors.append("STEP_RECONCILED run.recommended requires non-empty payload.planned_steps")
        return errors

    if etype == "run.rerouted":
        prev_pid = payload.get("previous_plan_id")
        new_pid = payload.get("new_plan_id")
        if "previous_plan_id" in payload and not _non_empty_str(prev_pid):
            errors.append("payload.previous_plan_id must be non-empty when present")
        if "new_plan_id" in payload and not _non_empty_str(new_pid):
            errors.append("payload.new_plan_id must be non-empty when present")
        if _non_empty_str(prev_pid) and _non_empty_str(new_pid) and prev_pid == new_pid:
            errors.append("payload.new_plan_id cannot equal previous_plan_id (cycle)")
        prev_strat = payload.get("previous_strategy")
        new_strat = payload.get("new_strategy")
        if prev_strat is not None and prev_strat not in EXECUTION_STRATEGIES:
            errors.append(f"payload.previous_strategy must be one of {sorted(EXECUTION_STRATEGIES)}")
        if new_strat is not None and new_strat not in EXECUTION_STRATEGIES:
            errors.append(f"payload.new_strategy must be one of {sorted(EXECUTION_STRATEGIES)}")
        tsig = payload.get("trigger_signal")
        has_tsig = False
        if tsig is not None:
            if isinstance(tsig, str):
                has_tsig = _non_empty_str(tsig)
                if not has_tsig:
                    errors.append("payload.trigger_signal must be non-empty")
            elif isinstance(tsig, dict):
                has_tsig = _non_empty_str(tsig.get("type")) or _non_empty_str(tsig.get("kind")) or _non_empty_str(tsig.get("signal"))
                if not has_tsig:
                    errors.append("payload.trigger_signal object requires non-empty type, kind, or signal")
            else:
                errors.append("payload.trigger_signal must be a non-empty string or object")
        if prev_strat is not None and new_strat is not None and prev_strat != new_strat:
            if not (_non_empty_str(payload.get("reroute_reason")) or has_tsig):
                errors.append("run.rerouted strategy change requires reroute_reason or trigger_signal")
        affected = payload.get("affected_step_ids")
        if affected is not None and (not isinstance(affected, list) or not all(_non_empty_str(s) for s in affected)):
            errors.append("payload.affected_step_ids must be a list of non-empty strings")
        for key in ("added_steps", "revised_steps"):
            step_list = payload.get(key)
            if step_list is not None:
                if not isinstance(step_list, list):
                    errors.append(f"payload.{key} must be a list")
                else:
                    for idx, st in enumerate(step_list):
                        if not isinstance(st, dict) or not _non_empty_str(st.get("step_id")):
                            errors.append(f"payload.{key}[{idx}] requires non-empty step_id")
                        else:
                            _validate_units_dict(st.get("planned_units"), f"payload.{key}[{idx}].planned_units", errors)
                            if "strategy_budget" in st:
                                _validate_strategy_budget(st.get("strategy_budget"), f"payload.{key}[{idx}].strategy_budget", errors)
        return errors

    # run.execution
    level = payload.get("reconciliation_level")
    if level is not None and level not in RECONCILIATION_LEVELS:
        errors.append(f"payload.reconciliation_level must be one of {sorted(RECONCILIATION_LEVELS)}")
    plan_ref = payload.get("reconciles_plan_id")
    if level == "STEP_RECONCILED" and not _non_empty_str(plan_ref):
        errors.append("STEP_RECONCILED run.execution requires non-empty payload.reconciles_plan_id")

    _validate_telemetry_block(payload.get("telemetry_raw"), "payload.telemetry_raw", errors)
    if "economic_comparison" in payload:
        _validate_economic_comparison(payload.get("economic_comparison"), "payload.economic_comparison", errors)
    if "missed_opportunities" in payload:
        _validate_missed_opportunities(payload.get("missed_opportunities"), "payload.missed_opportunities", errors)
    for top_int_field in ("reused_results_count", "final_delivered_units"):
        val = payload.get(top_int_field)
        if val is not None and not _is_non_negative_int(val):
            errors.append(f"payload.{top_int_field} must be a non-negative integer")

    ver = payload.get("verification_results")
    if ver is not None:
        if not isinstance(ver, dict):
            errors.append("payload.verification_results must be an object")
        else:
            ratio = ver.get("completeness_ratio")
            status = ver.get("execution_status")
            if isinstance(ratio, str):
                m = RATIO_RE.match(ratio.strip())
                if m:
                    num, den = int(m.group(1)), int(m.group(2))
                    if num > den or (den == 0 and num > 0):
                        errors.append(f"verification_results.completeness_ratio {ratio!r} cannot exceed denominator")
                    if num == 0 and den > 0 and status == "COMPLETED":
                        errors.append("verification_results.execution_status cannot be COMPLETED when completeness_ratio is 0/N")
                    elif num < den and status == "COMPLETED":
                        has_partial_auth = ver.get("partial_acceptance_verified") is True or _non_empty_str(ver.get("partial_completion_reason"))
                        if not has_partial_auth:
                            errors.append(f"verification_results.execution_status COMPLETED with partial ratio {ratio!r} requires partial_acceptance_verified or partial_completion_reason")
            if status == "COMPLETED":
                if ver.get("process_executed") is False or ver.get("output_produced") is False:
                    errors.append("verification_results.execution_status COMPLETED requires process_executed and output_produced")

    units = payload.get("executed_units")
    if units is not None:
        if not isinstance(units, list):
            errors.append("payload.executed_units must be a list")
        else:
            seen_exec = set()
            has_plan = _non_empty_str(plan_ref) and level != "SUMMARY"
            for idx, unit in enumerate(units):
                uprefix = f"payload.executed_units[{idx}]"
                if not isinstance(unit, dict):
                    errors.append(f"{uprefix} must be an object")
                    continue
                eid = unit.get("exec_id")
                if not _non_empty_str(eid):
                    errors.append(f"{uprefix} requires non-empty exec_id")
                elif eid in seen_exec:
                    errors.append(f"duplicate executed unit exec_id: {eid}")
                else:
                    seen_exec.add(eid)
                _validate_units_dict(unit.get("actual_units"), f"{uprefix}.actual_units", errors)
                _validate_telemetry_block(unit.get("telemetry"), f"{uprefix}.telemetry", errors)
                if "strategy_outcome" in unit:
                    _validate_strategy_outcome(unit.get("strategy_outcome"), f"{uprefix}.strategy_outcome", errors)
                rel = unit.get("relation_to_plan")
                if rel is not None and rel not in RELATION_TO_PLAN_VALUES:
                    errors.append(f"{uprefix}.relation_to_plan must be one of {sorted(RELATION_TO_PLAN_VALUES)}")
                linked = unit.get("linked_step_ids")
                if linked is not None and (not isinstance(linked, list) or not all(_non_empty_str(s) for s in linked)):
                    errors.append(f"{uprefix}.linked_step_ids must be a list of non-empty strings")
                    linked = None
                linked_list = linked or []
                if not has_plan:
                    if rel in POINTWISE_PLAN_RELATIONS or linked_list:
                        errors.append(f"{uprefix} cannot declare pointwise plan relation {rel!r} or linked_step_ids without a plan (use SUMMARY_UNLINKED)")
                else:
                    if rel == "1:1" and len(linked_list) != 1:
                        errors.append(f"{uprefix} with relation_to_plan '1:1' requires exactly 1 linked_step_id")
                    elif rel == "N:1_merged" and len(set(linked_list)) < 2:
                        errors.append(f"{uprefix} with relation_to_plan 'N:1_merged' requires at least 2 distinct linked_step_ids")
                    elif rel in {"1:N_split", "N:M_restructured", "REPLACED", "REWORK"} and len(linked_list) < 1:
                        errors.append(f"{uprefix} with relation_to_plan {rel!r} requires at least 1 linked_step_id")
                    elif rel == "SUMMARY_UNLINKED" and linked_list:
                        errors.append(f"{uprefix} with SUMMARY_UNLINKED must have empty linked_step_ids")
    return errors


def _trace_plan_chain(
    rec: Dict[str, Any],
    reroutes: List[Dict[str, Any]],
    planned_by_id: Dict[str, Dict[str, Any]],
    errors: List[str],
) -> Tuple[List[str], set, Dict[str, Dict[str, Any]]]:
    initial_pid = rec.get("plan_id")
    plan_chain: List[str] = [initial_pid] if _non_empty_str(initial_pid) else []
    known_plan_ids = set(plan_chain)
    known_steps: Dict[str, Dict[str, Any]] = dict(planned_by_id)
    for idx, rr in enumerate(reroutes):
        if not isinstance(rr, dict):
            errors.append(f"reroute[{idx}] must be an object")
            continue
        prev_pid = rr.get("previous_plan_id")
        new_pid = rr.get("new_plan_id")
        if _non_empty_str(prev_pid):
            if not known_plan_ids:
                errors.append(f"reroute[{idx}].previous_plan_id {prev_pid!r} references missing initial plan")
            elif prev_pid not in known_plan_ids:
                errors.append(f"reroute[{idx}].previous_plan_id {prev_pid!r} is not in known plan chain {plan_chain}")
        elif _non_empty_str(new_pid) and known_plan_ids:
            errors.append(f"reroute[{idx}] introduces new_plan_id {new_pid!r} without previous_plan_id")
        if _non_empty_str(new_pid):
            if _non_empty_str(prev_pid) and new_pid == prev_pid:
                errors.append(f"reroute[{idx}] self-cycle on plan_id {new_pid!r}")
            elif new_pid in known_plan_ids:
                errors.append(f"reroute[{idx}].new_plan_id {new_pid!r} introduces plan revision cycle")
            else:
                plan_chain.append(new_pid)
                known_plan_ids.add(new_pid)
        for sid in (rr.get("affected_step_ids") or []):
            if sid not in known_steps and known_steps:
                errors.append(f"reroute[{idx}].affected_step_id {sid!r} not found in planned steps")
        for key in ("added_steps", "revised_steps"):
            for st in (rr.get(key) or []):
                if isinstance(st, dict) and _non_empty_str(st.get("step_id")):
                    known_steps[st["step_id"]] = st
    return plan_chain, known_plan_ids, known_steps


def _active_primary_units(executed_units: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Exclude REWORK units and superseded units replaced by a REPLACED unit on identical steps."""
    replaced_signatures = {
        tuple(sorted(u.get("linked_step_ids") or []))
        for u in executed_units
        if isinstance(u, dict) and u.get("relation_to_plan") == "REPLACED" and u.get("linked_step_ids")
    }
    active: List[Dict[str, Any]] = []
    for u in executed_units:
        if not isinstance(u, dict):
            continue
        rel = u.get("relation_to_plan")
        if rel == "REWORK":
            continue
        if rel in {"1:1", "1:N_split", "N:1_merged"}:
            sig = tuple(sorted(u.get("linked_step_ids") or []))
            if u.get("superseded") or (sig and sig in replaced_signatures):
                continue
        active.append(u)
    return active


def _aggregate_delivered_across_steps(
    step_values: Dict[str, int],
    unlinked_sum: int,
    planned_by_id: Dict[str, Dict[str, Any]],
    den: Optional[int],
) -> int:
    """Distinguish partitioned steps from sequential multi-stage pipelines on the same item set."""
    if not step_values:
        return unlinked_sum
    if len(step_values) > 1 and den and den > 0:
        planned_for_active = [
            (planned_by_id.get(sid) or {}).get("planned_units", {}).get("logical_units")
            for sid in step_values
        ]
        # When every stage with output planned `den` items (e.g. Extract 100 -> Classify 100 -> Deliver 100),
        # stages operate sequentially on the same item set rather than disjoint partitions.
        if all(_is_non_negative_int(p) and p == den for p in planned_for_active):
            return min(step_values.values()) + unlinked_sum
    return sum(step_values.values()) + unlinked_sum


def _check_quantitative_coherence(
    exe: Dict[str, Any],
    executed_units: List[Dict[str, Any]],
    planned_by_id: Dict[str, Dict[str, Any]],
    planned_logical_units: int,
    errors: List[str],
    exec_limits: List[str],
    *,
    require_unit_counts: bool = True,
) -> Tuple[str, Dict[str, int]]:
    before_errors = len(errors)
    totals = {
        "logical_units": 0,
        "unique_units": 0,
        "processed_units": 0,
        "delivered_units": 0,
        "reused_units": 0,
        "reconstructed_units": 0,
        "batches_executed": 0,
    }
    for top_int_field in ("reused_results_count", "final_delivered_units"):
        val = exe.get(top_int_field)
        if val is not None and not _is_non_negative_int(val):
            errors.append(f"payload.{top_int_field} must be a non-negative integer")

    for idx, u in enumerate(executed_units):
        if isinstance(u, dict) and u.get("actual_units") is not None:
            _validate_units_dict(u.get("actual_units"), f"executed_units[{idx}].actual_units", errors)

    active_units = _active_primary_units(executed_units)
    ver = exe.get("verification_results") if isinstance(exe.get("verification_results"), dict) else {}
    ratio_str = ver.get("completeness_ratio")
    num = den = None
    if isinstance(ratio_str, str):
        m = RATIO_RE.match(ratio_str.strip())
        if m:
            num, den = int(m.group(1)), int(m.group(2))
            if num > den or (den == 0 and num > 0):
                errors.append(f"completeness_ratio {ratio_str!r} cannot exceed denominator")

    units_with_counts = 0
    explicit_delivered_by_step: Dict[str, int] = {}
    explicit_delivered_unlinked = 0
    units_with_explicit_delivered = 0
    final_tagged_delivered = 0
    has_final_tag = False

    logical_by_step: Dict[str, int] = {}
    logical_unlinked = 0
    dedup_ambiguous_units = bool(exe.get("deduplication_applied"))

    for u in active_units:
        au = u.get("actual_units")
        if not isinstance(au, dict):
            continue
        if any(k in au for k in totals):
            units_with_counts += 1
        batches = au.get("batches_executed")
        proc = au.get("processed_units")
        lu = au.get("logical_units")
        uu = au.get("unique_units")
        deliv = au.get("delivered_units")
        if _is_non_negative_int(lu) and _is_non_negative_int(uu) and uu < lu:
            dedup_ambiguous_units = True
        if batches == 0:
            if (_is_non_negative_int(proc) and proc > 0) or (
                _is_non_negative_int(lu) and lu > 0 and not (au.get("reused_from_cache") or au.get("deterministic_shortcut"))
            ):
                errors.append(f"{u.get('exec_id') or '?'}: claims positive processed/logical units with batches_executed == 0")
        for k in totals:
            val = au.get(k)
            if _is_non_negative_int(val):
                totals[k] += val

        linked = [s for s in (u.get("linked_step_ids") or []) if _non_empty_str(s)]
        step_bucket = "|".join(sorted(set(linked))) if linked else ""
        if _is_non_negative_int(deliv):
            units_with_explicit_delivered += 1
            if u.get("is_final_delivery") or u.get("delivery_scope") == "final":
                has_final_tag = True
                final_tagged_delivered += deliv
            elif step_bucket:
                explicit_delivered_by_step[step_bucket] = explicit_delivered_by_step.get(step_bucket, 0) + deliv
            else:
                explicit_delivered_unlinked += deliv
        if _is_non_negative_int(lu):
            if step_bucket:
                logical_by_step[step_bucket] = logical_by_step.get(step_bucket, 0) + lu
            else:
                logical_unlinked += lu

    raw_reused = exe.get("reused_results_count") if _is_non_negative_int(exe.get("reused_results_count")) else 0
    positive_unit_reuse = totals["reused_units"] + totals["reconstructed_units"]
    additional_reuse = 0 if exe.get("delivered_units_includes_reused") else (raw_reused + positive_unit_reuse)

    has_top_final = _is_non_negative_int(exe.get("final_delivered_units"))
    if has_top_final:
        effective_delivered = int(exe["final_delivered_units"])
    elif has_final_tag:
        effective_delivered = final_tagged_delivered
    elif units_with_explicit_delivered > 0:
        effective_delivered = _aggregate_delivered_across_steps(explicit_delivered_by_step, explicit_delivered_unlinked, planned_by_id, den)
    else:
        effective_delivered = 0

    totals["effective_delivered_units"] = effective_delivered

    if units_with_counts == 0 and not has_top_final and raw_reused == 0:
        if require_unit_counts and (planned_logical_units > 0 or (num is not None and num > 0)):
            exec_limits.append("unit_quantitative_counts_not_reported")
            return "PARTIAL", totals
        return ("INCONSISTENT" if len(errors) > before_errors else "UNAVAILABLE"), totals

    total_work = (
        totals["processed_units"] + totals["logical_units"] + totals["unique_units"]
        + effective_delivered + raw_reused + totals["reused_units"] + totals["reconstructed_units"]
    )
    if num is not None and num > 0:
        if total_work == 0:
            errors.append(f"completeness_ratio {ratio_str!r} incompatible with 0 executed/delivered units and no reused source")
        elif has_top_final or units_with_explicit_delivered > 0:
            # Explicit delivered_units is NEVER bypassed by boolean dedup flags or reused_results_count == 0.
            accounted = effective_delivered + (additional_reuse if effective_delivered < num else 0)
            if accounted < num:
                errors.append(
                    f"completeness_ratio {ratio_str!r} exceeds verified delivered/reused units ({accounted})"
                )
        elif dedup_ambiguous_units:
            # Deduplication/shortcut declared without explicit delivered_units or final_delivered_units cannot be verified as VERIFIED.
            if (totals["processed_units"] + raw_reused + totals["reused_units"] + totals["reconstructed_units"]) == 0:
                errors.append(f"completeness_ratio {ratio_str!r} incompatible with 0 processed/delivered units")
            else:
                exec_limits.append("delivered_units_not_reported_for_deduplicated_output")
        else:
            logical_cov = _aggregate_delivered_across_steps(logical_by_step, logical_unlinked, planned_by_id, den)
            accounted = logical_cov + additional_reuse
            if accounted < num:
                errors.append(
                    f"completeness_ratio {ratio_str!r} exceeds logical/reused units ({accounted})"
                )

    if len(errors) > before_errors:
        return "INCONSISTENT", totals
    if exec_limits:
        return "PARTIAL", totals
    return "VERIFIED", totals


def _check_telemetry_coherence(
    exe: Dict[str, Any],
    executed_units: List[Dict[str, Any]],
    errors: List[str],
    telemetry_limits: List[str],
) -> str:
    before_errors = len(errors)
    traw = exe.get("telemetry_raw")
    _validate_telemetry_block(traw, "telemetry_raw", errors)
    for idx, u in enumerate(executed_units):
        if isinstance(u, dict):
            _validate_telemetry_block(u.get("telemetry"), f"executed_units[{idx}].telemetry", errors)

    if not isinstance(traw, dict):
        if len(errors) > before_errors:
            return "INCONSISTENT"
        if any(isinstance(u, dict) and isinstance(u.get("telemetry"), dict) for u in executed_units):
            telemetry_limits.append("run_telemetry_raw_unavailable")
            return "PARTIAL"
        return "UNAVAILABLE"

    if traw.get("measurement_status") != "MEASURED":
        if len(errors) > before_errors:
            return "INCONSISTENT"
        telemetry_limits.append(f"telemetry_status_{str(traw.get('measurement_status') or 'UNKNOWN').lower()}")
        return "PARTIAL" if traw.get("measurement_status") else "UNAVAILABLE"

    scope = str(traw.get("scope") or "coordinator_plus_branches_deduplicated")
    if scope == "coordinator_only":
        telemetry_limits.append("telemetry_raw_scope_coordinator_only")
        return "INCONSISTENT" if len(errors) > before_errors else "PARTIAL"

    run_conv = traw.get("convention")
    token_metrics = ("input_tokens", "output_tokens", "cached_input_tokens", "uncached_input_tokens", "reasoning_output_tokens")
    disjoint_sums = {"input_tokens": 0, "output_tokens": 0}
    disjoint_counts = {"input_tokens": 0, "output_tokens": 0}
    skipped_mismatch = False

    for idx, u in enumerate(executed_units):
        if not isinstance(u, dict):
            continue
        utel = u.get("telemetry")
        if not isinstance(utel, dict) or utel.get("excluded_from_run_total"):
            continue
        if utel.get("measurement_status") != "MEASURED":
            continue
        uconv = utel.get("convention")
        if run_conv and uconv and run_conv != uconv:
            skipped_mismatch = True
            continue
        eid = u.get("exec_id") or f"executed_units[{idx}]"
        for m in token_metrics:
            rv, uv = traw.get(m), utel.get(m)
            if _is_non_negative_number(rv) and _is_non_negative_number(uv) and rv < uv:
                errors.append(f"telemetry_raw.{m} ({rv}) < {eid}.telemetry.{m} ({uv}) under compatible scope/convention")
        r_wall, u_wall = traw.get("elapsed_wall_s"), utel.get("elapsed_wall_s")
        if _is_non_negative_number(r_wall) and _is_non_negative_number(u_wall) and r_wall + 1e-6 < u_wall:
            errors.append(f"telemetry_raw.elapsed_wall_s ({r_wall}) < {eid}.telemetry.elapsed_wall_s ({u_wall})")
        if not utel.get("overlapping_telemetry") and not utel.get("shared_with_parent"):
            for m in ("input_tokens", "output_tokens"):
                uv = utel.get(m)
                if _is_non_negative_number(uv):
                    disjoint_sums[m] += uv
                    disjoint_counts[m] += 1

    for m in ("input_tokens", "output_tokens"):
        rv = traw.get(m)
        if disjoint_counts[m] >= 2 and _is_non_negative_number(rv) and rv < disjoint_sums[m]:
            errors.append(f"telemetry_raw.{m} ({rv}) < sum of disjoint measured units ({disjoint_sums[m]})")

    if len(errors) > before_errors:
        return "INCONSISTENT"
    has_economic_counter = any(_is_non_negative_number(traw.get(f)) for f in ECONOMIC_TELEMETRY_FIELDS)
    if not has_economic_counter:
        has_duration = _is_non_negative_number(traw.get("elapsed_wall_s")) or _is_non_negative_number(traw.get("active_human_s"))
        if has_duration:
            telemetry_limits.append("duration_only_not_economic_measurement")
        else:
            telemetry_limits.append("measured_telemetry_missing_counters")
        return "PARTIAL"
    if skipped_mismatch:
        telemetry_limits.append("mixed_unit_telemetry_conventions_not_comparable")
        return "PARTIAL"
    return "VERIFIED"


def _unit_has_strategy_outcome(unit: Any) -> bool:
    if not isinstance(unit, dict):
        return False
    so = unit.get("strategy_outcome")
    return isinstance(so, dict) and _non_empty_str(so.get("actual_strategy"))


def _aggregate_dimension_status(
    part_statuses: List[str],
    *,
    has_errors: bool = False,
    has_limits: bool = False,
) -> str:
    """Unified coverage rule: a dimension is VERIFIED iff all pertinent parts are sufficiently and coherently documented."""
    if has_errors or any(st == "INCONSISTENT" for st in part_statuses):
        return "INCONSISTENT"
    if not part_statuses:
        return "PARTIAL" if has_limits else "UNVERIFIED"
    if has_limits or any(st != "VERIFIED" for st in part_statuses):
        return "PARTIAL"
    return "VERIFIED"


def _summarize_units_strategy_coverage(
    units: List[Dict[str, Any]],
    *,
    deduplicate_exec_id: bool = False,
) -> Dict[str, Any]:
    """Summarize execution- and unit-level strategy coverage before filtering out missing outcomes."""
    seen_keys = set()
    dedup_units: List[Dict[str, Any]] = []
    for u in units:
        if not isinstance(u, dict):
            continue
        if deduplicate_exec_id:
            eid = u.get("exec_id")
            key = ("id", eid) if _non_empty_str(eid) else ("obj", id(u))
            if key in seen_keys:
                continue
            seen_keys.add(key)
        dedup_units.append(u)

    total_exec = len(dedup_units)
    documented_units = [u for u in dedup_units if _unit_has_strategy_outcome(u)]
    doc_exec = len(documented_units)
    missing_exec = total_exec - doc_exec
    coverage_complete = (total_exec > 0 and missing_exec == 0)

    if total_exec == 0:
        cov_status = "NO_EXECUTIONS"
    elif coverage_complete:
        cov_status = "COMPLETE"
    elif doc_exec > 0:
        cov_status = "PARTIAL"
    else:
        cov_status = "MISSING"

    active = _active_primary_units(dedup_units)
    has_shared_merge = any(u.get("relation_to_plan") == "N:1_merged" for u in dedup_units)
    missing_non_primary = any(
        (u.get("superseded") is True or u.get("relation_to_plan") == "REWORK")
        and not _unit_has_strategy_outcome(u)
        for u in dedup_units
    )

    quantity_reconstructible = False
    quantity_limit: Optional[str] = None
    known_lu: Optional[int] = 0
    total_lu: Optional[int] = 0
    ratio_str: Optional[str] = None

    if total_exec == 0:
        quantity_reconstructible = False
    elif not deduplicate_exec_id and has_shared_merge:
        known_lu = None
        total_lu = None
        quantity_limit = "shared_merged_unit_not_uniquely_attributable_to_single_lot"
    elif missing_non_primary:
        known_lu = None
        total_lu = None
        quantity_limit = "non_primary_rework_or_superseded_strategy_missing"
    elif active:
        lu_vals = [(u.get("actual_units") or {}).get("logical_units") for u in active]
        deliv_vals = [(u.get("actual_units") or {}).get("delivered_units") for u in active]
        if all(_is_non_negative_int(v) for v in lu_vals):
            total_lu = sum(int(v) for v in lu_vals)
            known_lu = sum(
                int((u.get("actual_units") or {}).get("logical_units"))
                for u in active if _unit_has_strategy_outcome(u)
            )
            quantity_reconstructible = True
            ratio_str = f"{known_lu}/{total_lu}"
        elif all(_is_non_negative_int(v) for v in deliv_vals):
            total_lu = sum(int(v) for v in deliv_vals)
            known_lu = sum(
                int((u.get("actual_units") or {}).get("delivered_units"))
                for u in active if _unit_has_strategy_outcome(u)
            )
            quantity_reconstructible = True
            ratio_str = f"{known_lu}/{total_lu}"
        else:
            known_lu = None
            total_lu = None
            quantity_limit = "unit_quantities_missing_or_ambiguous"
    else:
        known_lu = None
        total_lu = None
        quantity_limit = "unit_quantities_missing_or_ambiguous"

    return {
        "status": cov_status,
        "coverage_complete": coverage_complete,
        "total_executions": total_exec,
        "documented_executions": doc_exec,
        "missing_executions": missing_exec,
        "quantity_reconstructible": quantity_reconstructible,
        "known_logical_units": known_lu,
        "total_logical_units": total_lu,
        "ratio": ratio_str,
        "quantity_limit": quantity_limit,
    }


def _compute_strategy_reconciliation(
    rec: Dict[str, Any],
    exe: Dict[str, Any],
    reroutes: List[Dict[str, Any]],
    planned_by_id: Dict[str, Dict[str, Any]],
    known_steps: Dict[str, Dict[str, Any]],
    executed_units: List[Dict[str, Any]],
    tel_status: str,
    telemetry_limits: List[str],
    errors: List[str],
    exec_limits: List[str],
    *,
    rec_events_meta: Optional[List[Dict[str, Any]]] = None,
    first_exec_occurred_at: Optional[str] = None,
    vault_lesson_index: Optional[Dict[str, Dict[str, Any]]] = None,
    removed_steps: Optional[Any] = None,
) -> Optional[Dict[str, Any]]:
    """Compute Block B / B.1 strategy budget vs outcome reconciliation without touching legacy runs."""
    has_block_b = any(
        k in rec for k in ("budget_timing", "prior_lessons_consulted")
    ) or any(
        k in exe for k in ("economic_comparison", "missed_opportunities")
    ) or any(
        isinstance(st, dict) and "strategy_budget" in st for st in known_steps.values()
    ) or any(
        isinstance(u, dict) and "strategy_outcome" in u for u in executed_units
    ) or any(
        isinstance(rr, dict) and any(k in rr for k in ("previous_strategy", "new_strategy", "trigger_signal", "prior_lessons_consulted"))
        for rr in reroutes
    )
    if not has_block_b:
        return None

    strategy_limits: List[str] = []

    def _add_limit(msg: str, *, also_exec: bool = False) -> None:
        if msg not in strategy_limits:
            strategy_limits.append(msg)
        if also_exec and msg not in exec_limits:
            exec_limits.append(msg)

    # 1. Per-lot reconciliation setup & actual strategy accounting (B1-A, B1-B)
    units_by_step: Dict[str, List[Dict[str, Any]]] = {}
    unlinked_units: List[Dict[str, Any]] = []
    for u in executed_units:
        if not isinstance(u, dict):
            continue
        linked = [s for s in (u.get("linked_step_ids") or []) if _non_empty_str(s)]
        if linked:
            for sid in linked:
                units_by_step.setdefault(sid, []).append(u)
        else:
            unlinked_units.append(u)

    reroutes_by_step: Dict[str, List[Dict[str, Any]]] = {}
    for rr in reroutes:
        if not isinstance(rr, dict):
            continue
        touched = set(rr.get("affected_step_ids") or [])
        for key in ("added_steps", "revised_steps"):
            for st in (rr.get(key) or []):
                if isinstance(st, dict) and _non_empty_str(st.get("step_id")):
                    touched.add(st["step_id"])
        for sid in touched:
            reroutes_by_step.setdefault(sid, []).append(rr)

    lot_entries: List[Dict[str, Any]] = []
    lot_by_step: Dict[str, Dict[str, Any]] = {}
    ordered_steps: List[Tuple[str, Dict[str, Any]]] = []
    seen_sids = set()
    for sid, st in planned_by_id.items():
        ordered_steps.append((sid, st))
        seen_sids.add(sid)
    for sid, st in known_steps.items():
        if sid not in seen_sids:
            ordered_steps.append((sid, st))
            seen_sids.add(sid)

    if not ordered_steps and unlinked_units:
        for idx, u in enumerate(unlinked_units):
            sid = u.get("exec_id") or f"UNLINKED_{idx}"
            ordered_steps.append((sid, {}))
            units_by_step[sid] = [u]

    lots_with_budget = 0
    lots_with_outcome = 0
    direct_motivated = 0
    direct_unevaluated = 0
    planned_strategy_counts: Dict[str, int] = {k: 0 for k in sorted(EXECUTION_STRATEGIES)}
    planned_strategy_counts["UNSPECIFIED"] = 0
    executed_strategy_counts: Dict[str, int] = {k: 0 for k in sorted(EXECUTION_STRATEGIES)}
    final_strategy_counts: Dict[str, int] = {k: 0 for k in sorted(EXECUTION_STRATEGIES)}
    final_strategy_counts["UNKNOWN"] = 0
    attempted_delegations = 0
    completed_delegations = 0
    abandoned_planned_delegations = 0
    unknown_actual_strategy_lots = 0
    partial_actual_strategy_lots = 0
    complete_actual_strategy_lots = 0
    full_rework_delegations = 0
    partial_rework_delegations = 0
    returned_to_direct_count = 0
    deviations_count = 0
    strategy_inconsistencies_count = 0
    removed_step_ids = set(removed_steps or ())

    for sid, st in ordered_steps:
        sb = st.get("strategy_budget") if isinstance(st.get("strategy_budget"), dict) else None
        dec = sb.get("decision") if (sb and isinstance(sb.get("decision"), dict)) else {}
        planned_strat = dec.get("strategy")
        if sb is not None:
            lots_with_budget += 1
        if planned_strat in planned_strategy_counts:
            planned_strategy_counts[planned_strat] += 1
        else:
            planned_strategy_counts["UNSPECIFIED"] += 1

        direct_cls = None
        if planned_strat == "DIRECT":
            if sb.get("alternatives_evaluated") is False or (
                not isinstance(sb.get("best_alternative"), dict) and sb.get("alternatives_evaluated") is not True
            ):
                direct_cls = "DIRECT_ALTERNATIVES_NOT_EVALUATED"
                direct_unevaluated += 1
            else:
                direct_cls = "DIRECT_MOTIVATED"
                direct_motivated += 1

        l_units = units_by_step.get(sid, [])
        l_reroutes = reroutes_by_step.get(sid, [])
        lot_cov = _summarize_units_strategy_coverage(l_units, deduplicate_exec_id=False)
        if lot_cov["quantity_limit"]:
            _add_limit(lot_cov["quantity_limit"])

        outcomes_list = [
            (u, u.get("strategy_outcome"))
            for u in l_units
            if _unit_has_strategy_outcome(u)
        ]
        if outcomes_list:
            lots_with_outcome += 1
        actual_strats = [so.get("actual_strategy") for _, so in outcomes_list if so.get("actual_strategy")]

        is_removed_unexecuted = (lot_cov["total_executions"] == 0 and sid in removed_step_ids)
        if lot_cov["coverage_complete"]:
            actual_strategy_status = "RECORDED"
            complete_actual_strategy_lots += 1
        elif lot_cov["documented_executions"] > 0 and lot_cov["missing_executions"] > 0:
            actual_strategy_status = "PARTIAL"
            partial_actual_strategy_lots += 1
            _add_limit("partial_strategy_outcome_coverage_for_executed_lot", also_exec=True)
        elif is_removed_unexecuted:
            actual_strategy_status = "REMOVED"
        else:
            actual_strategy_status = "UNKNOWN"
            if lot_cov["total_executions"] > 0 or executed_units:
                unknown_actual_strategy_lots += 1
                _add_limit("missing_strategy_outcome_for_executed_lot", also_exec=True)

        # Do not promote an earlier outcome to final_strategy if the last pertinent unit lacks strategy_outcome
        all_primary_units = [u for u in l_units if u.get("relation_to_plan") != "REWORK"]
        last_pertinent_u = all_primary_units[-1] if all_primary_units else (l_units[-1] if l_units else None)
        tail_unit = l_units[-1] if l_units else None
        if (
            last_pertinent_u is not None
            and _unit_has_strategy_outcome(last_pertinent_u)
            and (tail_unit is None or _unit_has_strategy_outcome(tail_unit))
        ):
            final_u = last_pertinent_u
            final_so = final_u.get("strategy_outcome")
            final_strat = final_so.get("actual_strategy")
        else:
            final_u, final_so = (None, {})
            final_strat = None

        intermediate_strats: List[str] = []
        for s_exec in actual_strats:
            if s_exec not in intermediate_strats and s_exec != final_strat:
                intermediate_strats.append(s_exec)
        if not intermediate_strats and len(actual_strats) > 1 and actual_strats[0] != final_strat:
            intermediate_strats.append(actual_strats[0])

        strategy_sequence_complete = bool(lot_cov["coverage_complete"])
        if lot_cov["total_executions"] == 0:
            strategy_sequence_type = "EMPTY"
        elif not strategy_sequence_complete:
            strategy_sequence_type = "INCOMPLETE"
        elif len(set(actual_strats)) > 1:
            strategy_sequence_type = "MIXED_COMPLETE"
        else:
            strategy_sequence_type = "UNIFORM_COMPLETE"

        for s_distinct in set(actual_strats):
            if s_distinct in executed_strategy_counts:
                executed_strategy_counts[s_distinct] += 1
        if final_strat in final_strategy_counts:
            final_strategy_counts[final_strat] += 1
        else:
            final_strategy_counts["UNKNOWN"] += 1

        delegation_attempted = "DELEGATE" in actual_strats
        if delegation_attempted:
            attempted_delegations += 1
        elif planned_strat == "DELEGATE" and lot_cov["coverage_complete"]:
            # Never declare planned delegation abandoned/not-attempted from an incomplete trace
            abandoned_planned_delegations += 1

        rework_performed = any(
            so.get("rework_performed") is True or u.get("relation_to_plan") == "REWORK"
            for u, so in outcomes_list
        ) or any(u.get("relation_to_plan") == "REWORK" for u in l_units)
        explicit_scopes = [so.get("rework_scope") for _, so in outcomes_list if so.get("rework_scope")]
        scopes = set(explicit_scopes)
        if "full" in scopes:
            rework_scope = "full"
        elif "partial" in scopes or (rework_performed and scopes != {"none"}):
            rework_scope = "partial"
        else:
            rework_scope = "none"

        returned_direct = any(so.get("returned_to_direct") is True for _, so in outcomes_list) or (
            delegation_attempted
            and any(u.get("relation_to_plan") == "REPLACED" and so.get("actual_strategy") == "DIRECT" for u, so in outcomes_list)
        )
        if returned_direct:
            returned_to_direct_count += 1

        # Detect incompatible rework / return-to-direct signals instead of silently downgrading or escalating
        lot_inconsistencies: List[str] = []
        if returned_direct and not any(s != "DIRECT" for s in actual_strats):
            first_ret_idx = next(
                (
                    i for i, u in enumerate(l_units)
                    if _unit_has_strategy_outcome(u) and (
                        u["strategy_outcome"].get("returned_to_direct") is True
                        or (u.get("relation_to_plan") == "REPLACED" and u["strategy_outcome"].get("actual_strategy") == "DIRECT")
                    )
                ),
                0,
            )
            missing_before_ret = any(not _unit_has_strategy_outcome(u) for u in l_units[:first_ret_idx])
            if lot_cov["coverage_complete"] or not missing_before_ret:
                lot_inconsistencies.append(f"returned_to_direct_without_attempted_non_direct_execution:{sid}")
            else:
                _add_limit(f"unverified_return_to_direct_with_missing_prior_outcome:{sid}")

        planned_lu = (st.get("planned_units") or {}).get("logical_units")
        discarded_delegate = any(
            so.get("actual_strategy") == "DELEGATE"
            and (
                so.get("result_usability") == "unusable"
                or (
                    u.get("superseded") is True
                    and ((u.get("actual_units") or {}).get("delivered_units") in (0, None))
                )
            )
            for u, so in outcomes_list
        )
        full_replacement = any(
            u.get("relation_to_plan") in {"REPLACED", "REWORK"}
            and so.get("actual_strategy") != "DELEGATE"
            and ((u.get("actual_units") or {}).get("reused_units") in (0, None))
            and (
                not _is_non_negative_int(planned_lu)
                or ((u.get("actual_units") or {}).get("delivered_units") or 0) >= planned_lu
            )
            for u, so in outcomes_list
        )
        if delegation_attempted and discarded_delegate and full_replacement:
            if scopes <= {"partial", "none"} and scopes:
                lot_inconsistencies.append(f"incompatible_rework_signals_discarded_delegation_marked_{sorted(scopes)[0]}:{sid}")
            elif any(so.get("rework_performed") is False for _, so in outcomes_list):
                lot_inconsistencies.append(f"incompatible_rework_signals_rework_performed_false_with_full_replacement:{sid}")

        if lot_inconsistencies:
            strategy_inconsistencies_count += 1
            for inc_msg in lot_inconsistencies:
                _add_limit(inc_msg)
                if inc_msg not in errors:
                    errors.append(inc_msg)

        full_rework_del = bool(
            delegation_attempted
            and not lot_inconsistencies
            and (
                rework_scope == "full"
                or (discarded_delegate and full_replacement and not (scopes <= {"partial", "none"} and scopes))
            )
        )
        partial_rework_del = bool(
            delegation_attempted
            and not lot_inconsistencies
            and not full_rework_del
            and rework_scope == "partial"
        )
        if full_rework_del:
            full_rework_delegations += 1
        elif partial_rework_del:
            partial_rework_delegations += 1

        if delegation_attempted and any(
            so.get("actual_strategy") == "DELEGATE" and so.get("result_usability") in {"usable", "partial"}
            for _, so in outcomes_list
        ):
            completed_delegations += 1

        if lot_inconsistencies:
            delegation_outcome_class = "INCONSISTENT"
        elif planned_strat == "DELEGATE" and not delegation_attempted:
            if lot_cov["coverage_complete"]:
                delegation_outcome_class = "PLANNED_NOT_ATTEMPTED"
            elif lot_cov["documented_executions"] > 0:
                delegation_outcome_class = "PLANNED_EXECUTION_INCOMPLETE"
            else:
                delegation_outcome_class = "PLANNED_EXECUTION_UNKNOWN"
        elif delegation_attempted:
            if full_rework_del:
                delegation_outcome_class = "FULL_REWORK"
            elif not lot_cov["coverage_complete"]:
                delegation_outcome_class = "ATTEMPTED_TRACE_INCOMPLETE"
            elif partial_rework_del:
                delegation_outcome_class = "COMPLETED_PARTIAL_REWORK"
            elif returned_direct or final_strat != "DELEGATE":
                delegation_outcome_class = "SWITCHED_FOR_REMAINING"
            elif final_so.get("result_usability") == "unusable":
                delegation_outcome_class = "FAILED_UNUSABLE"
            else:
                delegation_outcome_class = "COMPLETED_USABLE"
        else:
            delegation_outcome_class = None

        unit_part_statuses = [
            "VERIFIED" if _unit_has_strategy_outcome(u) else "PARTIAL"
            for u in l_units
        ]
        if is_removed_unexecuted and not lot_inconsistencies:
            lot_strat_status = "VERIFIED"
        else:
            lot_strat_status = _aggregate_dimension_status(
                unit_part_statuses,
                has_errors=bool(lot_inconsistencies),
                has_limits=bool(
                    lot_cov["missing_executions"] > 0
                    or (lot_cov["total_executions"] == 0 and executed_units)
                    or lot_cov["quantity_limit"] is not None
                ),
            )

        deviated = bool(
            (planned_strat and actual_strats and any(s != planned_strat for s in actual_strats))
            or l_reroutes
        )
        if deviated:
            deviations_count += 1

        dec_res = dec.get("resource") if isinstance(dec.get("resource"), dict) else {}
        out_res = final_so.get("resource") if isinstance(final_so.get("resource"), dict) else {}
        dec_eff = dec.get("effort") if isinstance(dec.get("effort"), dict) else {}
        out_eff = final_so.get("effort") if isinstance(final_so.get("effort"), dict) else {}

        batches_exec = sum(
            (u.get("actual_units") or {}).get("batches_executed", 0)
            for u in l_units
            if isinstance(u.get("actual_units"), dict) and _is_non_negative_int((u.get("actual_units") or {}).get("batches_executed"))
        )
        lot_entry = {
            "step_id": sid,
            "lot_id": (sb or {}).get("lot_id") or sid,
            "planned_strategy": planned_strat,
            "actual_strategies": actual_strats,
            "intermediate_strategies": intermediate_strats,
            "actual_strategy_status": actual_strategy_status,
            "lot_strategy_verification_status": lot_strat_status,
            "strategy_coverage": lot_cov,
            "strategy_sequence_complete": strategy_sequence_complete,
            "strategy_sequence_type": strategy_sequence_type,
            "final_strategy": final_strat,
            "delegation_attempted": delegation_attempted,
            "delegation_outcome_class": delegation_outcome_class,
            "direct_classification": direct_cls,
            "resource_trace": {
                "recommended": dec_res.get("recommended"),
                "selectable": dec_res.get("selectable"),
                "used": out_res.get("used"),
                "selection_mode": out_res.get("selection_mode") or dec_res.get("selection_mode"),
                "observability": out_res.get("observability"),
            },
            "effort_trace": {
                "recommended": dec_eff.get("recommended"),
                "selectable": dec_eff.get("selectable"),
                "used": out_eff.get("used"),
                "selection_mode": out_eff.get("selection_mode") or dec_eff.get("selection_mode"),
                "observability": out_eff.get("observability"),
            },
            "aggregation_planned": dec.get("aggregation"),
            "aggregation_actual": final_so.get("actual_aggregation"),
            "planned_logical_units": planned_lu,
            "executed_batches": batches_exec,
            "result_usability": final_so.get("result_usability"),
            "integration_cost": final_so.get("integration_cost"),
            "rework_performed": rework_performed,
            "rework_scope": rework_scope,
            "returned_to_direct": returned_direct,
            "full_rework_delegation": full_rework_del,
            "partial_rework_delegation": partial_rework_del,
            "lot_inconsistencies": lot_inconsistencies,
            "strategy_deviated": deviated,
            "reroutes_affecting_lot": len(l_reroutes),
            "repeat_choice": final_so.get("repeat_choice"),
        }
        lot_entries.append(lot_entry)
        lot_by_step[sid] = lot_entry

    # 2. Budget completeness, joint temporal coherence & original-budget preservation (B1-C, B9)
    total_planned_lots = len(planned_by_id)
    if total_planned_lots == 0:
        budget_completeness = "COMPLETE" if lots_with_budget > 0 else "MISSING"
    elif lots_with_budget == total_planned_lots:
        budget_completeness = "COMPLETE"
    elif lots_with_budget > 0:
        budget_completeness = "PARTIAL"
    else:
        budget_completeness = "MISSING"

    if budget_completeness != "COMPLETE" and (total_planned_lots > 0 or rec):
        _add_limit("comparative_budget_missing_or_incomplete")

    bt = rec.get("budget_timing") if isinstance(rec.get("budget_timing"), dict) else {}
    bt_mode = bt.get("recording_mode")
    ev_at = rec_events_meta[0].get("occurred_at") if rec_events_meta else None
    ev_dt = _parse_utc_dt(ev_at)
    rec_dt = _parse_utc_dt(bt.get("recorded_at"))
    dec_dt = _parse_utc_dt(bt.get("decided_at"))
    first_exec_dt = _parse_utc_dt(first_exec_occurred_at)

    timing_anomalies: List[str] = []
    if dec_dt is not None and rec_dt is not None and dec_dt > rec_dt:
        timing_anomalies.append("decided_at_after_recorded_at")
    if dec_dt is not None and ev_dt is not None and dec_dt > ev_dt:
        timing_anomalies.append("decided_at_after_event_occurred_at")
    if rec_dt is not None and ev_dt is not None and rec_dt > ev_dt:
        timing_anomalies.append("recorded_at_after_event_occurred_at")
    if bt_mode == "pre_execution" and first_exec_dt is not None:
        if any(dt is not None and dt > first_exec_dt for dt in (dec_dt, rec_dt, ev_dt)):
            timing_anomalies.append("pre_execution_claim_after_first_execution")

    deferred_attested = False
    if timing_anomalies:
        budget_timeliness = "INCONSISTENT"
        for ta in timing_anomalies:
            _add_limit(ta)
            if ta not in errors:
                errors.append(ta)
    elif bt_mode == "retrospective" or bt.get("before_onerous_work") is False:
        budget_timeliness = "RETROSPECTIVE"
        _add_limit("budget_recorded_after_execution", also_exec=True)
    elif bt_mode == "deferred_recording":
        if first_exec_dt is not None and (dec_dt is None or dec_dt > first_exec_dt):
            budget_timeliness = "RETROSPECTIVE"
            _add_limit("budget_recorded_after_execution", also_exec=True)
        else:
            budget_timeliness = "DEFERRED_RECORDING"
            deferred_attested = True
    elif first_exec_dt is not None and any(dt is not None and dt > first_exec_dt for dt in (ev_dt, rec_dt, dec_dt)):
        budget_timeliness = "RETROSPECTIVE"
        _add_limit("budget_recorded_after_execution", also_exec=True)
    elif bt_mode == "pre_execution" or (ev_dt is not None and (first_exec_dt is None or ev_dt <= first_exec_dt)):
        budget_timeliness = "PRE_EXECUTION"
        if executed_units and (ev_dt is None or first_exec_dt is None):
            _add_limit("insufficient_timestamps_for_pre_execution_proof")
    else:
        budget_timeliness = "UNSPECIFIED"
        _add_limit("budget_timing_unspecified")

    probative_pre_execution = bool(
        budget_timeliness == "PRE_EXECUTION"
        and not timing_anomalies
        and budget_completeness == "COMPLETE"
        and ev_dt is not None
        and (
            not executed_units
            or (
                first_exec_dt is not None
                and ev_dt <= first_exec_dt
                and (dec_dt is None or dec_dt <= first_exec_dt)
                and (rec_dt is None or rec_dt <= first_exec_dt)
            )
        )
    )

    original_budget_preserved = True
    if rec_events_meta and len(rec_events_meta) >= 2:
        first_p = rec_events_meta[0].get("payload") or {}
        first_pid = first_p.get("plan_id")
        first_canon = json.dumps(first_p.get("planned_steps") or [], sort_keys=True, ensure_ascii=False)
        for later in rec_events_meta[1:]:
            lp = later.get("payload") or {}
            if _non_empty_str(first_pid) and lp.get("plan_id") == first_pid:
                later_canon = json.dumps(lp.get("planned_steps") or [], sort_keys=True, ensure_ascii=False)
                if later_canon != first_canon:
                    original_budget_preserved = False
                    if "retroactive_budget_rewrite_detected" not in errors:
                        errors.append("retroactive_budget_rewrite_detected")

    # 3. Economic telemetry, separated dimensions & verifiable savings comparison (B1-E)
    if "duration_only_not_economic_measurement" in telemetry_limits:
        econ_tel_status = "DURATION_ONLY_NOT_ECONOMIC"
    elif tel_status == "VERIFIED":
        econ_tel_status = "MEASURED_ECONOMIC"
    elif tel_status == "INCONSISTENT":
        econ_tel_status = "INCONSISTENT"
    elif tel_status == "PARTIAL":
        econ_tel_status = "PARTIAL"
    else:
        econ_tel_status = "UNAVAILABLE"

    traw = exe.get("telemetry_raw") if isinstance(exe.get("telemetry_raw"), dict) else {}
    telemetry_dimensions = {
        "duration_observed": _is_non_negative_number(traw.get("elapsed_wall_s")),
        "human_time_observed": _is_non_negative_number(traw.get("active_human_s")),
        "tokens_observed": any(_is_non_negative_number(traw.get(f)) for f in ("input_tokens", "output_tokens", "cached_input_tokens", "uncached_input_tokens", "reasoning_output_tokens")),
        "monetary_verified_observed": bool(_is_non_negative_number(traw.get("monetary_cost")) and traw.get("tariff_verified") is True),
        "quota_observed": _is_non_negative_number(traw.get("quota_units")),
        "integration_cost_observed": any(le.get("integration_cost") is not None for le in lot_entries),
    }

    ec = exe.get("economic_comparison") if isinstance(exe.get("economic_comparison"), dict) else {}
    declared_savings_status = ec.get("savings_claim_status") or "UNAVAILABLE"
    savings_verification_limits: List[str] = []
    if declared_savings_status == "MEASURED":
        if ec.get("has_direct_measured_baseline") is not True or tel_status != "VERIFIED":
            savings_verification_status = "INCONSISTENT"
            savings_status = "INCONSISTENT"
            if "measured_savings_claim_without_measured_comparative_telemetry" not in errors:
                errors.append("measured_savings_claim_without_measured_comparative_telemetry")
        else:
            missing_terms: List[str] = []
            b_val = ec.get("baseline_value")
            o_val = ec.get("observed_value")
            m_unit = str(ec.get("metric_unit") or "").strip()
            if not _is_non_negative_number(b_val):
                missing_terms.append("missing_baseline_value")
            if not _is_non_negative_number(o_val):
                missing_terms.append("missing_observed_value")
            if not _non_empty_str(m_unit):
                missing_terms.append("missing_metric_unit")
            elif m_unit.lower() in DURATION_ONLY_METRIC_UNITS:
                missing_terms.append("duration_only_metric_unit")
            elif m_unit.lower() in MONETARY_METRIC_UNITS and ec.get("monetary_tariff_verified") is not True:
                missing_terms.append("unverified_monetary_tariff")
            if not _non_empty_str(ec.get("data_source")):
                missing_terms.append("missing_data_source")
            if not _non_empty_str(ec.get("comparison_scope")):
                missing_terms.append("missing_comparison_scope")
            if ec.get("comparable_conditions") is not True:
                missing_terms.append("comparable_conditions_not_verified")
            if ec.get("quality_equivalent_verified") is not True:
                missing_terms.append("quality_equivalence_not_verified")
            if ec.get("overhead_included") is not True:
                missing_terms.append("overhead_not_included")

            if _is_non_negative_number(b_val) and _is_non_negative_number(o_val) and o_val > b_val:
                savings_verification_status = "INCONSISTENT"
                savings_status = "INCONSISTENT"
                if "measured_savings_observed_exceeds_baseline" not in errors:
                    errors.append("measured_savings_observed_exceeds_baseline")
            elif m_unit in {"input_tokens", "output_tokens"} and _is_non_negative_number(o_val) and _is_non_negative_number(traw.get(m_unit)) and float(o_val) != float(traw[m_unit]):
                savings_verification_status = "INCONSISTENT"
                savings_status = "INCONSISTENT"
                if "measured_savings_observed_contradicts_telemetry" not in errors:
                    errors.append("measured_savings_observed_contradicts_telemetry")
            elif missing_terms:
                savings_verification_status = "DECLARED_UNVERIFIED"
                savings_status = "DECLARED_UNVERIFIED"
                savings_verification_limits.extend(missing_terms)
                _add_limit("unverified_declared_measured_savings")
            else:
                savings_verification_status = "MEASURED_VERIFIED"
                savings_status = "MEASURED"
    elif declared_savings_status == "ESTIMATED":
        savings_verification_status = "ESTIMATED"
        savings_status = "ESTIMATED"
    elif declared_savings_status == "INFERRED":
        savings_verification_status = "INFERRED"
        savings_status = "INFERRED"
    else:
        savings_verification_status = "UNAVAILABLE"
        savings_status = "UNAVAILABLE"

    # 4. Missed opportunities relational verification & deduplication (B1-D, B10)
    missed = exe.get("missed_opportunities") if isinstance(exe.get("missed_opportunities"), list) else []
    mo_counted = mo_hypothetical = mo_insufficient = 0
    mo_unresolved_or_inconsistent = mo_duplicates_ignored = 0
    opp_anomalies: List[str] = []
    seen_opp_keys = set()
    for item in missed:
        if not isinstance(item, dict):
            continue
        sid = item.get("step_id")
        if known_steps:
            step_exists = sid in known_steps
        else:
            step_exists = sid in lot_by_step
        if not step_exists:
            mo_unresolved_or_inconsistent += 1
            msg = f"missed_opportunity_unknown_step:{sid}"
            opp_anomalies.append(msg)
            _add_limit(msg)
            continue

        c_strat = item.get("chosen_strategy")
        lot_ref = lot_by_step.get(sid) or {}
        lot_actuals = lot_ref.get("actual_strategies") or []
        lot_planned = lot_ref.get("planned_strategy")
        if lot_actuals:
            strat_matches = c_strat in lot_actuals
        elif lot_planned:
            strat_matches = (c_strat == lot_planned)
        else:
            strat_matches = False
        if not strat_matches:
            mo_unresolved_or_inconsistent += 1
            msg = f"missed_opportunity_chosen_strategy_mismatch:{sid}"
            opp_anomalies.append(msg)
            _add_limit(msg)
            continue

        dedup_key = (
            sid,
            c_strat,
            item.get("alternative_strategy"),
            item.get("alternative_resource"),
            item.get("alternative_effort"),
            item.get("decision_point") or item.get("reroute_id") or "",
        )
        if dedup_key in seen_opp_keys:
            mo_duplicates_ignored += 1
            msg = f"missed_opportunity_duplicate:{sid}"
            opp_anomalies.append(msg)
            _add_limit(msg)
            continue
        seen_opp_keys.add(dedup_key)

        emode = item.get("evidence_mode")
        mst = item.get("status")
        if emode == "insufficient_information" or mst == "NOT_EVALUATED":
            mo_insufficient += 1
        elif emode == "hypothetical_only" or mst == "HYPOTHESIS":
            mo_hypothetical += 1
        elif (
            emode in {"known_test_alternative", "verified_comparative_evidence"}
            and mst in {None, "RECORDED"}
            and item.get("alternative_selectable") is True
            and item.get("alternative_adequate_quality") is True
            and item.get("net_convenient_after_overhead") is True
        ):
            mo_counted += 1

    # 5. Prior lessons consulted & invalid-citation checks (B8)
    lessons_consulted: List[Dict[str, Any]] = []
    if isinstance(rec.get("prior_lessons_consulted"), list):
        lessons_consulted.extend(x for x in rec["prior_lessons_consulted"] if isinstance(x, dict))
    for rr in reroutes:
        if isinstance(rr, dict) and isinstance(rr.get("prior_lessons_consulted"), list):
            lessons_consulted.extend(x for x in rr["prior_lessons_consulted"] if isinstance(x, dict))
    lessons_applied = 0
    lessons_excluded = 0
    cited_invalid: List[str] = []
    for lc in lessons_consulted:
        eff = lc.get("effect")
        if eff in PRIOR_LESSON_ACTIVE_EFFECTS:
            lessons_applied += 1
            seid = lc.get("source_event_id")
            if seid and vault_lesson_index and seid in vault_lesson_index:
                meta_l = vault_lesson_index[seid]
                if meta_l.get("retracted") or meta_l.get("superseded"):
                    cited_invalid.append(seid)
                    if "cited_superseded_or_retracted_lesson" not in errors:
                        errors.append("cited_superseded_or_retracted_lesson")
        elif eff in PRIOR_LESSON_EFFECTS:
            lessons_excluded += 1

    run_cov = _summarize_units_strategy_coverage(executed_units, deduplicate_exec_id=True)
    if run_cov["quantity_limit"]:
        _add_limit(run_cov["quantity_limit"])
    run_cov.update({
        "complete_lots": complete_actual_strategy_lots,
        "partial_lots": partial_actual_strategy_lots,
        "missing_lots": unknown_actual_strategy_lots,
        "total_lots": len(lot_entries),
    })

    if not executed_units and not errors and not strategy_limits:
        strategy_verification_status = "UNVERIFIED"
    else:
        strategy_verification_status = _aggregate_dimension_status(
            [le["lot_strategy_verification_status"] for le in lot_entries],
            has_errors=bool(errors),
            has_limits=bool(strategy_limits) or not run_cov["coverage_complete"],
        )

    return {
        "strategy_verification_status": strategy_verification_status,
        "strategy_verification_limits": strategy_limits,
        "strategy_coverage": run_cov,
        "budget_completeness": budget_completeness,
        "budget_timeliness": budget_timeliness,
        "probative_pre_execution": probative_pre_execution,
        "deferred_recording_attested": deferred_attested,
        "original_budget_preserved": original_budget_preserved,
        "economic_telemetry_status": econ_tel_status,
        "telemetry_dimensions": telemetry_dimensions,
        "savings_claim_status": savings_status,
        "declared_savings_claim_status": declared_savings_status,
        "savings_verification_status": savings_verification_status,
        "savings_verification_limits": savings_verification_limits,
        "lot_reconciliation": lot_entries,
        "summary": {
            "lots_with_budget": lots_with_budget,
            "lots_with_outcome": lots_with_outcome,
            "complete_actual_strategy_lots_count": complete_actual_strategy_lots,
            "partial_actual_strategy_lots_count": partial_actual_strategy_lots,
            "unknown_actual_strategy_lots_count": unknown_actual_strategy_lots,
            "direct_motivated_count": direct_motivated,
            "direct_unevaluated_count": direct_unevaluated,
            "planned_strategy_counts": planned_strategy_counts,
            "executed_strategy_counts": executed_strategy_counts,
            "final_strategy_counts": final_strategy_counts,
            "delegated_lots_count": executed_strategy_counts["DELEGATE"],
            "attempted_delegations_count": attempted_delegations,
            "completed_delegations_count": completed_delegations,
            "abandoned_planned_delegations_count": abandoned_planned_delegations,
            "deterministic_lots_count": executed_strategy_counts["DETERMINISTIC"],
            "direct_lots_count": executed_strategy_counts["DIRECT"],
            "blocked_lots_count": executed_strategy_counts["BLOCKED"],
            "full_rework_delegations_count": full_rework_delegations,
            "partial_rework_delegations_count": partial_rework_delegations,
            "returned_to_direct_count": returned_to_direct_count,
            "strategy_deviations_count": deviations_count,
            "strategy_inconsistencies_count": strategy_inconsistencies_count,
            "reroutes_count": len(reroutes),
            "missed_opportunities_counted": mo_counted,
            "hypothetical_opportunities_count": mo_hypothetical,
            "insufficient_info_opportunities_count": mo_insufficient,
            "unresolved_or_inconsistent_opportunities_count": mo_unresolved_or_inconsistent,
            "duplicate_opportunities_ignored_count": mo_duplicates_ignored,
            "opportunity_anomalies": opp_anomalies,
            "savings_claim_status": savings_status,
            "declared_savings_claim_status": declared_savings_status,
            "savings_verification_status": savings_verification_status,
            "economic_telemetry_status": econ_tel_status,
            "prior_lessons_applied_count": lessons_applied,
            "prior_lessons_excluded_count": lessons_excluded,
            "cited_invalid_lessons": cited_invalid,
        },
    }


def reconcile_run_plan_and_execution(
    recommended_payload: Optional[Dict[str, Any]],
    execution_payload: Optional[Dict[str, Any]],
    reroute_payloads: Optional[List[Dict[str, Any]]] = None,
    *,
    rec_events_meta: Optional[List[Dict[str, Any]]] = None,
    first_exec_occurred_at: Optional[str] = None,
    vault_lesson_index: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Deterministically reconcile plan chain, executed units, quantities, and telemetry."""
    rec = recommended_payload or {}
    exe = execution_payload or {}
    reroutes = reroute_payloads or []
    errors: List[str] = []
    exec_limits: List[str] = []
    telemetry_limits: List[str] = []

    level = exe.get("reconciliation_level") or rec.get("reconciliation_level") or "SUMMARY"
    planned_steps = rec.get("planned_steps") or []
    executed_units = exe.get("executed_units") or []
    removed_steps = exe.get("removed_step_ids") or []

    planned_by_id: Dict[str, Dict[str, Any]] = {}
    planned_logical_units = 0
    for s in planned_steps:
        if isinstance(s, dict) and _non_empty_str(s.get("step_id")):
            planned_by_id[s["step_id"]] = s
            lu = (s.get("planned_units") or {}).get("logical_units")
            if _is_non_negative_int(lu):
                planned_logical_units += lu

    plan_chain, known_plan_ids, known_steps = _trace_plan_chain(rec, reroutes, planned_by_id, errors)

    reconciled_against = None
    exe_plan_ref = exe.get("reconciles_plan_id")
    if _non_empty_str(exe_plan_ref) and known_plan_ids:
        if exe_plan_ref not in known_plan_ids:
            errors.append(f"reconciles_plan_id {exe_plan_ref!r} not in known plan chain {plan_chain}")
        elif exe_plan_ref == plan_chain[-1]:
            reconciled_against = "LATEST_PLAN"
        elif exe_plan_ref == plan_chain[0]:
            reconciled_against = "INITIAL_PLAN_AFTER_REROUTE"
        else:
            reconciled_against = "INTERMEDIATE_PLAN"

    if execution_payload is None and (planned_steps or level == "STEP_RECONCILED"):
        exec_limits.append("execution_not_recorded_yet")
        strat_recon = _compute_strategy_reconciliation(
            rec, exe, reroutes, planned_by_id, known_steps, executed_units,
            "UNAVAILABLE", telemetry_limits, errors, exec_limits,
            rec_events_meta=rec_events_meta,
            first_exec_occurred_at=first_exec_occurred_at,
            vault_lesson_index=vault_lesson_index,
        )
        early_out: Dict[str, Any] = {
            "valid": not errors,
            "status": "INCONSISTENT" if errors else "PARTIAL",
            "reconciliation_level": level,
            "reconciled_against": reconciled_against,
            "plan_chain": plan_chain,
            "quantitative_verification": "UNAVAILABLE",
            "telemetry_verification": "UNAVAILABLE",
            "verification_limits": exec_limits,
            "errors": errors,
            "summary": {
                "planned_steps_count": len(planned_by_id),
                "executed_units_count": 0,
                "covered_steps_count": 0,
                "removed_steps_count": 0,
                "n1_merged_units": 0,
                "rework_units": 0,
                "unplanned_additions": 0,
                "reroutes_count": len(reroutes),
                "planned_logical_units_sum": planned_logical_units,
            },
        }
        if strat_recon is not None:
            early_out["strategy_reconciliation"] = strat_recon
        return early_out

    require_unit_counts = (level == "STEP_RECONCILED" or bool(planned_steps) or bool(executed_units))
    quant_status, quant_totals = _check_quantitative_coherence(
        exe, executed_units, planned_by_id, planned_logical_units, errors, exec_limits,
        require_unit_counts=require_unit_counts,
    )
    tel_status = _check_telemetry_coherence(exe, executed_units, errors, telemetry_limits)

    if level == "SUMMARY" and not planned_steps:
        if execution_payload is not None:
            for err in _validate_080_payload_semantics("run.execution", exe):
                if err not in errors:
                    errors.append(err)
        strat_recon = _compute_strategy_reconciliation(
            rec, exe, reroutes, planned_by_id, known_steps, executed_units,
            tel_status, telemetry_limits, errors, exec_limits,
            rec_events_meta=rec_events_meta,
            first_exec_occurred_at=first_exec_occurred_at,
            vault_lesson_index=vault_lesson_index,
        )
        ver = exe.get("verification_results") if isinstance(exe.get("verification_results"), dict) else None
        has_ver_ok = bool(ver and ver.get("execution_status") == "COMPLETED")
        if execution_payload is None:
            exec_limits.append("execution_not_recorded_yet")
        elif not ver and quant_status == "UNAVAILABLE":
            exec_limits.append("no_reconciliation_or_verification_evidence")
        elif ver and not has_ver_ok and quant_status not in {"VERIFIED", "INCONSISTENT"}:
            exec_limits.append(f"execution_status_{str(ver.get('execution_status') or 'UNVERIFIED').lower()}")

        all_limits = exec_limits + [x for x in telemetry_limits if x not in exec_limits]
        if errors:
            summary_status = "INCONSISTENT"
        elif exec_limits:
            summary_status = "PARTIAL"
        elif has_ver_ok or quant_status == "VERIFIED":
            summary_status = "SUMMARY_VERIFIED"
        else:
            summary_status = "PARTIAL"
        out_summary: Dict[str, Any] = {
            "valid": not errors,
            "status": summary_status,
            "reconciliation_level": "SUMMARY",
            "reconciled_against": reconciled_against,
            "plan_chain": plan_chain,
            "quantitative_verification": quant_status,
            "telemetry_verification": tel_status,
            "verification_limits": all_limits,
            "errors": errors,
            "summary": {
                "planned_steps_count": 0,
                "executed_units_count": len(executed_units),
                "reroutes_count": len(reroutes),
                **quant_totals,
            },
        }
        if strat_recon is not None:
            out_summary["strategy_reconciliation"] = strat_recon
        return out_summary

    if not planned_by_id and execution_payload is not None:
        exec_limits.append("initial_plan_not_available")

    covered_steps = set()
    removed_set = set()
    for sid in removed_steps:
        if known_steps and sid not in known_steps:
            errors.append(f"removed_step_id {sid!r} does not exist in planned_steps")
        removed_set.add(sid)

    seen_exec = set()
    primary_step_owners: Dict[str, str] = {}
    n1_merged_count = 0
    rework_count = 0
    unplanned_count = 0
    for u in executed_units:
        if not isinstance(u, dict):
            errors.append("executed_units entry must be an object")
            continue
        eid = u.get("exec_id")
        if not _non_empty_str(eid):
            errors.append("executed unit missing exec_id")
        elif eid in seen_exec:
            errors.append(f"duplicate exec_id {eid!r}")
        else:
            seen_exec.add(eid)
        rel = u.get("relation_to_plan")
        if rel == "N:1_merged":
            n1_merged_count += 1
        elif rel == "REWORK":
            rework_count += 1
        elif rel == "ADDED_UNPLANNED":
            unplanned_count += 1
        linked = u.get("linked_step_ids") or []
        if rel == "N:1_merged" and len(set(linked)) < 2:
            errors.append(f"{eid}: N:1_merged must link at least 2 distinct planned steps")
        for sid in linked:
            if known_steps and sid not in known_steps:
                errors.append(f"{eid}: linked_step_id {sid!r} not found in planned_steps")
            if sid in removed_set:
                errors.append(f"{eid}: step_id {sid!r} cannot be both executed and removed")
            if rel in {"1:1", "N:1_merged"}:
                if sid in primary_step_owners:
                    errors.append(f"step_id {sid!r} executed twice by primary units {primary_step_owners[sid]!r} and {eid!r} without 1:N_split or REWORK")
                else:
                    primary_step_owners[sid] = str(eid)
            covered_steps.add(sid)

    uncovered = sorted(set(planned_by_id) - covered_steps - removed_set)
    if uncovered:
        errors.append(f"planned steps neither executed nor removed: {', '.join(uncovered)}")

    if execution_payload is not None:
        for err in _validate_080_payload_semantics("run.execution", exe):
            if err not in errors:
                errors.append(err)
    if recommended_payload is not None:
        rec_ts = rec_events_meta[0].get("occurred_at") if rec_events_meta else None
        for err in _validate_080_payload_semantics("run.recommended", rec, event_occurred_at=rec_ts):
            if err not in errors:
                errors.append(err)
    for rr in reroutes:
        if isinstance(rr, dict):
            for err in _validate_080_payload_semantics("run.rerouted", rr):
                if err not in errors:
                    errors.append(err)

    strat_recon = _compute_strategy_reconciliation(
        rec, exe, reroutes, planned_by_id, known_steps, executed_units,
        tel_status, telemetry_limits, errors, exec_limits,
        rec_events_meta=rec_events_meta,
        first_exec_occurred_at=first_exec_occurred_at,
        vault_lesson_index=vault_lesson_index,
        removed_steps=removed_set,
    )

    all_limits = exec_limits + [x for x in telemetry_limits if x not in exec_limits]
    final_status = "INCONSISTENT" if errors else ("PARTIAL" if exec_limits else "VERIFIED")
    out: Dict[str, Any] = {
        "valid": not errors,
        "status": final_status,
        "reconciliation_level": level,
        "reconciled_against": reconciled_against,
        "plan_chain": plan_chain,
        "quantitative_verification": quant_status,
        "telemetry_verification": tel_status,
        "verification_limits": all_limits,
        "errors": errors,
        "summary": {
            "planned_steps_count": len(planned_by_id),
            "executed_units_count": len(executed_units),
            "covered_steps_count": len(covered_steps),
            "removed_steps_count": len(removed_set),
            "n1_merged_units": n1_merged_count,
            "rework_units": rework_count,
            "unplanned_additions": unplanned_count,
            "reroutes_count": len(reroutes),
            "planned_logical_units_sum": planned_logical_units,
            **quant_totals,
        },
    }
    if strat_recon is not None:
        out["strategy_reconciliation"] = strat_recon
    return out


def _validate_location(event: Dict[str, Any], path: Path) -> List[str]:
    errors: List[str] = []
    if not FILENAME_RE.match(path.name):
        errors.append("file name must use only letters, digits, '.', '_' and '-' and end in .json")
    eid, etype = event.get("event_id"), event.get("event_type")
    if isinstance(eid, str) and isinstance(etype, str):
        prefix = f"{eid}__{safe_slug(etype, max_len=40)}__"
        if not path.name.startswith(prefix):
            errors.append(f"file name must start with {prefix}")
    occurred = event.get("occurred_at")
    month, year = path.parent.name, path.parent.parent.name
    if _is_utc_timestamp(occurred) and month.isdigit() and year.isdigit():
        if (year, month) != (occurred[:4], occurred[5:7]):
            errors.append(f"file is in {year}/{month} but occurred_at is in {occurred[:4]}/{occurred[5:7]}")
    return errors


def check_event_file(path: Path) -> Dict[str, Any]:
    """Validate one event file without a Vault or configuration; report size and SHA-256."""
    path = Path(path)
    raw = path.read_bytes()
    result: Dict[str, Any] = {"file": str(path), "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    try:
        event = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        return {**result, "valid": False, "errors": [f"not valid UTF-8 JSON: {exc}"]}
    errors = validate_event(event, path)
    if isinstance(event, dict):
        result.update({"event_id": event.get("event_id"), "event_type": event.get("event_type")})
    return {**result, "valid": not errors, "errors": errors}


LESSON_KEYS = ("applies_when", "scope", "observed", "solution", "avoid", "evidence")
_LESSON_SPLIT = re.compile(r";\s*(?=(?:%s)\s*:)" % "|".join(LESSON_KEYS))
_LESSON_PART = re.compile(r"\s*(%s)\s*:\s*(.*)\Z" % "|".join(LESSON_KEYS), re.S)


def parse_lesson_notes(notes: Any) -> Dict[str, str]:
    """Read the note convention ``applies_when: ...; observed: ...; solution: ...``.

    Only the known keys open a new field, so a ';' inside a value is kept.
    Text that does not follow the convention yields an empty dict; the raw
    notes are always returned alongside.
    """
    if not isinstance(notes, str) or not notes.strip():
        return {}
    out: Dict[str, str] = {}
    for part in _LESSON_SPLIT.split(notes.strip()):
        m = _LESSON_PART.match(part)
        if m:
            out[m.group(1)] = m.group(2).strip().rstrip(";").strip()
    return out


def atomic_write_json(path: Path, data: Any, *, replace_existing: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".tmp-{new_ulid()}-{path.name}"
    raw = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    with open(tmp, "x", encoding="utf-8", newline="\n") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    # Same-directory rename is atomic on normal local filesystems. Readers skip .tmp-*.
    if replace_existing:
        os.replace(tmp, path)
    else:
        os.rename(tmp, path)


ENV_ENVIRONMENT_ID = "AWA_ENVIRONMENT_ID"
ENV_DEVICE_ID = "AWA_DEVICE_ID"
ENV_CONFIG_PATH = "AWA_CONFIG_PATH"
ENV_ISOLATED_ROOT = "AWA_ISOLATED_ROOT"


# Host indicators that may suggest which environment is running, never applied
# automatically: they are undocumented, can change between versions, and several
# hosts share them (Claude Code and Claude's cloud workspace both set CLAUDECODE=1,
# so it is not used; ANTIGRAVITY_LS_VERSION starts with "cli-" in both Antigravity
# IDE and CLI, so it is not used either). Observed in Antigravity IDE and Antigravity
# CLI on Windows, December 2026. Each entry: variable, accepted values -> suggestion
# (None: the value itself), and whether only the last path component is read.
HOST_HINTS = (
    ("ANTIGRAVITY_AUTH_SUCCESS_APP", None, False),
    ("DATA_CLOUD_CURR_IDE_NAME", {"antigravityide": "antigravity-ide"}, False),
    ("ANTIGRAVITY_VSCODE_HOST", {"1": "antigravity-ide"}, False),
    ("ANTIGRAVITY_APP_DATA_DIR", {"antigravity-cli": "antigravity-cli"}, True),
    ("ANTIGRAVITY_PROJECT_ID", {"default-cli-project": "antigravity-cli"}, False),
)


def host_environment_hint(environ: Optional[Dict[str, str]] = None) -> Optional[Dict[str, Any]]:
    """Suggest an environment_id from host variables, or None when nothing is recognized.

    Only a suggestion for the agent or the user to confirm; identity comes from the
    option, the AWA_ENVIRONMENT_ID variable or the configuration file.
    """
    env = os.environ if environ is None else environ
    evidence, suggestions = [], set()
    for var, mapping, last_component in HOST_HINTS:
        raw = (env.get(var) or "").strip()
        if last_component:
            raw = re.split(r"[\\/]", raw.rstrip("\\/"))[-1]
        if not raw:
            continue
        value = safe_slug(raw.lower(), "", max_len=48) if mapping is None else mapping.get(raw.lower())
        if value:
            evidence.append(var)
            suggestions.add(value)
    if not evidence:
        return None
    return {"suggested_environment_id": suggestions.pop() if len(suggestions) == 1 else None,
            "evidence": evidence, "applied": False}


def default_global_home() -> Path:
    return Path(os.path.expanduser("~/.ai-work-architect")).resolve()


def _is_within_dir(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def _ensure_within_perimeter(path: Path, perimeter: Optional[Path], label: str) -> Path:
    resolved = path.resolve()
    if perimeter is not None and not _is_within_dir(resolved, perimeter):
        raise IsolationViolationError(
            f"{label} resolves outside isolated_root perimeter ({perimeter.resolve()}): {resolved}"
        )
    return resolved


def _resolve_path_relative_to(raw: Any, base_dir: Optional[Path]) -> Path:
    p = Path(os.path.expanduser(str(raw)))
    if not p.is_absolute() and base_dir is not None:
        return (base_dir / p).resolve()
    return p.resolve()


def resolve_isolated_root(
    *,
    cli_isolated_root: Optional[Any] = None,
    cfg_isolated_root: Optional[Any] = None,
    environ: Optional[Dict[str, str]] = None,
) -> Optional[Path]:
    env = os.environ if environ is None else environ
    active: Optional[Path] = None
    if ENV_ISOLATED_ROOT in env:
        raw_env = str(env.get(ENV_ISOLATED_ROOT) or "").strip()
        if not raw_env:
            raise IsolationViolationError(f"{ENV_ISOLATED_ROOT} is set but empty")
        active = Path(os.path.expanduser(raw_env)).resolve()
    if cli_isolated_root is not None:
        raw_cli = str(cli_isolated_root).strip()
        if not raw_cli:
            raise IsolationViolationError("isolated_root option cannot be empty")
        cli_p = Path(os.path.expanduser(raw_cli)).resolve()
        if active is not None and not _is_within_dir(cli_p, active):
            raise IsolationViolationError(
                f"--isolated-root ({cli_p}) cannot widen {ENV_ISOLATED_ROOT} ({active})"
            )
        active = cli_p
    if cfg_isolated_root is not None:
        raw_cfg = str(cfg_isolated_root).strip()
        if raw_cfg:
            cfg_p = Path(os.path.expanduser(raw_cfg)).resolve()
            if active is not None:
                if _is_within_dir(cfg_p, active):
                    active = cfg_p
                elif _is_within_dir(active, cfg_p):
                    # Compatible wider config perimeter: preserve narrower active env/CLI perimeter.
                    pass
                else:
                    raise IsolationViolationError(
                        f"config isolated_root ({cfg_p}) is incompatible with active perimeter ({active})"
                    )
            else:
                active = cfg_p
    return active


def default_config_path(*, isolated_root: Optional[Path] = None, environ: Optional[Dict[str, str]] = None) -> Path:
    env = os.environ if environ is None else environ
    raw = env.get(ENV_CONFIG_PATH)
    if raw is not None:
        raw_s = str(raw).strip()
        if not raw_s:
            raise IsolationViolationError(f"{ENV_CONFIG_PATH} is set but empty")
        p = Path(os.path.expanduser(raw_s)).resolve()
        if isolated_root is not None:
            _ensure_within_perimeter(p, isolated_root, ENV_CONFIG_PATH)
        return p
    if isolated_root is not None:
        return (isolated_root.resolve() / ".awa" / "config.json")
    return Path(os.path.expanduser("~/.ai-work-architect/config.json"))


def default_local_vault(*, isolated_root: Optional[Path] = None, config_path: Optional[Path] = None) -> Path:
    if isolated_root is not None:
        return (isolated_root.resolve() / "vault")
    if config_path is not None:
        cfg_res = Path(config_path).resolve()
        if not _is_within_dir(cfg_res, default_global_home()):
            return (cfg_res.parent / "vault")
    return Path(os.path.expanduser("~/.ai-work-architect/vault"))


def _cache_path_for(
    vault_root: Path,
    *,
    isolated_root: Optional[Path] = None,
    config_path: Optional[Path] = None,
) -> Path:
    key = hashlib.sha256(str(vault_root.resolve()).encode("utf-8")).hexdigest()[:16]
    if isolated_root is not None:
        return isolated_root.resolve() / ".awa-cache" / f"{key}.db"
    if config_path is not None:
        cfg_res = Path(config_path).resolve()
        if not _is_within_dir(cfg_res, default_global_home()):
            return cfg_res.parent / ".awa-cache" / f"{key}.db"
    return default_global_home() / "cache" / f"{key}.db"


def _inspect_existing_config_isolation(
    cfg_path: Path,
    *,
    active_iso: Optional[Path] = None,
) -> Optional[Path]:
    """Read an existing config safely and preserve/enforce its isolated_root without widening.

    Refuses with IsolationViolationError if an existing file is malformed/unreadable or if an
    explicit active perimeter tries to widen or diverge from the persisted isolated_root.
    """
    cfg_p = Path(os.path.expanduser(str(cfg_path))).resolve()
    if not cfg_p.exists():
        return active_iso
    if not cfg_p.is_file():
        raise IsolationViolationError(f"Refusing to overwrite non-file AWA config path: {cfg_p}")
    try:
        data = json.loads(cfg_p.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise IsolationViolationError(
            f"Refusing to overwrite unreadable or malformed existing AWA config ({cfg_p}): {exc}"
        ) from exc
    if not isinstance(data, dict):
        raise IsolationViolationError(
            f"Refusing to overwrite malformed non-object AWA config JSON ({cfg_p})"
        )
    if "isolated_root" not in data or data["isolated_root"] is None:
        return active_iso
    raw_iso = data.get("isolated_root")
    if not isinstance(raw_iso, str) or not raw_iso.strip():
        raise IsolationViolationError(
            f"Refusing to overwrite config with invalid empty isolated_root in {cfg_p}"
        )
    existing_iso = _resolve_path_relative_to(raw_iso.strip(), cfg_p.parent)
    if active_iso is not None:
        act_res = Path(os.path.expanduser(str(active_iso))).resolve()
        if _is_within_dir(act_res, existing_iso):
            eff_iso = act_res
        else:
            raise IsolationViolationError(
                f"Cannot widen or escape existing config isolated_root ({existing_iso}) using ({act_res})"
            )
    else:
        eff_iso = existing_iso
    _ensure_within_perimeter(cfg_p, eff_iso, "config_path")
    return eff_iso


@dataclass
class AWAConfig:
    mode: str
    vault_root: str
    device_id: str
    environment_id: str
    config_path: Path
    cache_db: Optional[str] = None
    shared_provider: Optional[str] = None
    # Where device_id and environment_id came from: "config", "env" or "cli".
    identity_source: Optional[Dict[str, str]] = None
    isolated_root: Optional[str] = None

    @property
    def environment_key(self) -> str:
        return f"{safe_slug(self.device_id)}__{safe_slug(self.environment_id)}"

    def effective_isolated_root(self, environ: Optional[Dict[str, str]] = None) -> Optional[Path]:
        return resolve_isolated_root(cfg_isolated_root=self.isolated_root, environ=environ)

    def child_env(self, base_env: Optional[Dict[str, str]] = None) -> Dict[str, str]:
        """Return environment variables propagating this config and isolation perimeter to child processes."""
        out = dict(os.environ if base_env is None else base_env)
        out[ENV_CONFIG_PATH] = str(Path(self.config_path).resolve())
        iso = self.effective_isolated_root(environ=out)
        if iso is not None:
            out[ENV_ISOLATED_ROOT] = str(iso)
        if self.identity_source:
            if self.identity_source.get("environment_id") in {"cli", "env"}:
                out[ENV_ENVIRONMENT_ID] = self.environment_id
            if self.identity_source.get("device_id") in {"cli", "env"}:
                out[ENV_DEVICE_ID] = self.device_id
        return out

    @classmethod
    def load(
        cls,
        path: Optional[Path] = None,
        *,
        isolated_root: Optional[Path] = None,
        environ: Optional[Dict[str, str]] = None,
    ) -> "AWAConfig":
        active_iso = resolve_isolated_root(cli_isolated_root=isolated_root, environ=environ)
        if path is not None:
            p = Path(os.path.expanduser(str(path))).resolve()
            if active_iso is not None:
                _ensure_within_perimeter(p, active_iso, "config_path")
        else:
            p = default_config_path(isolated_root=active_iso, environ=environ)
        if not p.exists():
            raise FileNotFoundError(f"AWA is not initialized. Missing config: {p}")
        data = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"Invalid AWA config JSON object in {p}")
        for req in ("mode", "vault_root", "device_id", "environment_id"):
            if not _non_empty_str(data.get(req)):
                raise ValueError(f"Incomplete AWA config in {p}: missing {req}")
        raw_cfg_iso = data.get("isolated_root")
        cfg_iso_abs = _resolve_path_relative_to(raw_cfg_iso.strip(), p.parent) if _non_empty_str(raw_cfg_iso) else None
        eff_iso = resolve_isolated_root(
            cli_isolated_root=active_iso,
            cfg_isolated_root=cfg_iso_abs,
            environ=environ,
        )
        vault_path = _resolve_path_relative_to(data["vault_root"], p.parent)
        _ensure_within_perimeter(vault_path, eff_iso, "vault_root")
        raw_cache = data.get("cache_db")
        resolved_cache: Optional[str] = None
        if raw_cache is not None and str(raw_cache).strip():
            cpath = _resolve_path_relative_to(raw_cache, p.parent)
            _ensure_within_perimeter(cpath, eff_iso, "cache_db")
            resolved_cache = str(cpath)
        return cls(
            mode=data["mode"],
            vault_root=str(vault_path),
            device_id=data["device_id"],
            environment_id=data["environment_id"],
            config_path=p,
            cache_db=resolved_cache,
            shared_provider=data.get("shared_provider"),
            isolated_root=str(eff_iso) if eff_iso is not None else data.get("isolated_root"),
        )

    def with_identity_overrides(self, *, environment_id: Optional[str] = None, device_id: Optional[str] = None,
                                environ: Optional[Dict[str, str]] = None) -> "AWAConfig":
        """Return a copy whose identity is overridden for this session only.

        Precedence, per field: explicit argument (CLI option) > environment variable
        (AWA_ENVIRONMENT_ID, AWA_DEVICE_ID) > configuration file. Several agents on one
        device can then share one configuration and Vault while each records events
        under its own environment. The copy cannot be saved, so an override never
        rewrites the shared configuration.
        """
        env = os.environ if environ is None else environ
        values = {"environment_id": self.environment_id, "device_id": self.device_id}
        sources = {"environment_id": "config", "device_id": "config"}
        for field, cli_value, var in (("environment_id", environment_id, ENV_ENVIRONMENT_ID),
                                      ("device_id", device_id, ENV_DEVICE_ID)):
            for source, value in (("cli", cli_value), ("env", env.get(var))):
                if value is None:
                    continue
                value = str(value).strip()
                if not value:
                    raise ValueError(f"{field} override is empty ({'option' if source == 'cli' else var})")
                values[field], sources[field] = value, source
                break
        return AWAConfig(mode=self.mode, vault_root=self.vault_root, device_id=values["device_id"],
                         environment_id=values["environment_id"], config_path=self.config_path,
                         cache_db=self.cache_db, shared_provider=self.shared_provider,
                         identity_source=sources, isolated_root=self.isolated_root)

    def save(self) -> None:
        if self.identity_source and any(v != "config" for v in self.identity_source.values()):
            raise ValueError("refusing to save a configuration whose identity is overridden for this session")
        eff_iso = self.effective_isolated_root()
        cfg_p = Path(self.config_path).resolve()
        eff_iso = _inspect_existing_config_isolation(cfg_p, active_iso=eff_iso)
        _ensure_within_perimeter(cfg_p, eff_iso, "config_path")
        vault_p = _resolve_path_relative_to(self.vault_root, cfg_p.parent)
        _ensure_within_perimeter(vault_p, eff_iso, "vault_root")
        cache_val = self.cache_db
        if cache_val is not None and str(cache_val).strip():
            cpath = _resolve_path_relative_to(cache_val, cfg_p.parent)
            _ensure_within_perimeter(cpath, eff_iso, "cache_db")
            cache_val = str(cpath)
        cfg_p.parent.mkdir(parents=True, exist_ok=True)
        data: Dict[str, Any] = {
            "schema_version": "0.4",
            "mode": self.mode,
            "vault_root": str(vault_p),
            "device_id": self.device_id,
            "environment_id": self.environment_id,
            "cache_db": cache_val,
            "shared_provider": self.shared_provider,
            "updated_at": now_iso(),
        }
        if eff_iso is not None:
            data["isolated_root"] = str(eff_iso)
        elif self.isolated_root:
            data["isolated_root"] = self.isolated_root
        atomic_write_json(cfg_p, data, replace_existing=True)


CACHE_SCHEMA = r"""
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS seen_files (
  relpath TEXT PRIMARY KEY,
  event_id TEXT NOT NULL,
  size INTEGER,
  mtime_ns INTEGER,
  ingested_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
  event_id TEXT PRIMARY KEY,
  schema_version TEXT NOT NULL,
  event_type TEXT NOT NULL,
  occurred_at TEXT NOT NULL,
  run_id TEXT,
  project_id TEXT,
  task_family TEXT,
  environment TEXT,
  device_id TEXT,
  summary TEXT,
  payload_json TEXT,
  architect_version TEXT,
  source_relpath TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_run ON events(run_id);
CREATE INDEX IF NOT EXISTS idx_events_project ON events(project_id);
CREATE INDEX IF NOT EXISTS idx_events_type ON events(event_type);
CREATE INDEX IF NOT EXISTS idx_events_time ON events(occurred_at);

CREATE TABLE IF NOT EXISTS run_state (
  run_id TEXT PRIMARY KEY,
  project_id TEXT,
  task_family TEXT,
  description TEXT,
  environment TEXT,
  device_id TEXT,
  architect_version TEXT,
  status TEXT NOT NULL DEFAULT 'OPEN',
  outcome TEXT NOT NULL DEFAULT 'PENDING',
  started_at TEXT,
  ended_at TEXT,
  recommended_json TEXT,
  actual_json TEXT,
  last_reroute_json TEXT,
  reroute_count INTEGER NOT NULL DEFAULT 0,
  reconciliation_status TEXT,
  reconciliation_json TEXT,
  technical_status TEXT,
  delivery_status TEXT,
  execution_status TEXT,
  output_status TEXT,
  delivery_version INTEGER,
  contradictions_json TEXT,
  technical_verification_json TEXT,
  acceptance_status TEXT,
  acceptance_json TEXT,
  initial_outcome TEXT,
  outcome_history_json TEXT,
  failure_mode TEXT,
  notes TEXT,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_run_state_status ON run_state(status);
CREATE INDEX IF NOT EXISTS idx_run_state_project ON run_state(project_id);
CREATE INDEX IF NOT EXISTS idx_run_state_family ON run_state(task_family);

CREATE TABLE IF NOT EXISTS environment_profiles (
  environment_key TEXT PRIMARY KEY,
  device_id TEXT NOT NULL,
  environment_id TEXT NOT NULL,
  session_id TEXT,
  capabilities_json TEXT NOT NULL,
  last_verified TEXT NOT NULL,
  source_event_id TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS resource_observations (
  observation_id TEXT PRIMARY KEY,
  resource_id TEXT NOT NULL,
  environment_key TEXT,
  task_family TEXT,
  capability TEXT,
  assessment TEXT,
  confidence TEXT,
  evidence_type TEXT,
  configuration_json TEXT,
  metrics_json TEXT,
  notes TEXT,
  observed_at TEXT NOT NULL,
  source_event_id TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_resource_obs_task ON resource_observations(task_family);
CREATE INDEX IF NOT EXISTS idx_resource_obs_resource ON resource_observations(resource_id);

CREATE TABLE IF NOT EXISTS generic_observations (
  observation_id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,
  object_id TEXT,
  environment_key TEXT,
  task_family TEXT,
  outcome TEXT,
  payload_json TEXT,
  observed_at TEXT NOT NULL,
  source_event_id TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_generic_kind ON generic_observations(kind);

CREATE TABLE IF NOT EXISTS retractions (
  target_event_id TEXT PRIMARY KEY,
  retraction_event_id TEXT NOT NULL,
  reason TEXT,
  retracted_at TEXT NOT NULL
);
"""


class AWAVault:
    def __init__(
        self,
        config: AWAConfig,
        *,
        acceptance_verifier: Optional[Callable[[Dict[str, Any]], bool]] = None,
        verification_verifier: Optional[Callable[[Dict[str, Any]], bool]] = None,
    ):
        self.config = config
        self.acceptance_verifier = acceptance_verifier
        self.verification_verifier = verification_verifier
        eff_iso = config.effective_isolated_root()
        cfg_p = Path(config.config_path).resolve()
        _ensure_within_perimeter(cfg_p, eff_iso, "config_path")
        raw_root = _resolve_path_relative_to(config.vault_root, cfg_p.parent)
        self.root = _ensure_within_perimeter(raw_root, eff_iso, "vault_root")
        self.events_root = _ensure_within_perimeter(self.root / "events", eff_iso, "events_root")
        self.index_root = _ensure_within_perimeter(self.root / "index", eff_iso, "index_root")
        self.meta_root = _ensure_within_perimeter(self.root / "meta", eff_iso, "meta_root")
        if config.cache_db and str(config.cache_db).strip():
            cache_path = _resolve_path_relative_to(config.cache_db, cfg_p.parent)
        else:
            cache_path = _cache_path_for(self.root, isolated_root=eff_iso, config_path=cfg_p)
        cache_path = _ensure_within_perimeter(cache_path, eff_iso, "cache_db")
        self.isolated_root = eff_iso
        self.root.mkdir(parents=True, exist_ok=True)
        self.events_root.mkdir(parents=True, exist_ok=True)
        self.index_root.mkdir(parents=True, exist_ok=True)
        self.meta_root.mkdir(parents=True, exist_ok=True)
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path = cache_path
        preexisting_stale = False
        if cache_path.exists():
            tmp_conn = sqlite3.connect(str(cache_path), timeout=30)
            try:
                has_meta = tmp_conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='meta'"
                ).fetchone()
                if has_meta:
                    row = tmp_conn.execute("SELECT value FROM meta WHERE key='cache_schema'").fetchone()
                    if not row or row[0] != CACHE_VERSION:
                        preexisting_stale = True
            except sqlite3.DatabaseError:
                preexisting_stale = True
            finally:
                tmp_conn.close()
        if preexisting_stale:
            for suffix in ("", "-wal", "-shm"):
                Path(f"{cache_path}{suffix}").unlink(missing_ok=True)
        self.conn = sqlite3.connect(str(cache_path), timeout=30)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.execute("PRAGMA busy_timeout=30000")
        self.conn.executescript(CACHE_SCHEMA)
        row = self.conn.execute("SELECT value FROM meta WHERE key='cache_schema'").fetchone()
        if preexisting_stale or (row and row[0] != CACHE_VERSION):
            # The cache is disposable: rebuild it rather than trust an older projection.
            self.rebuild_cache()
        self._stamp_meta()

    def _stamp_meta(self) -> None:
        self.conn.execute("INSERT INTO meta(key,value) VALUES('cache_schema',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (CACHE_VERSION,))
        self.conn.execute("INSERT INTO meta(key,value) VALUES('vault_root',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(self.root),))
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    # ---------- event store ----------
    def _event_path(self, event: Dict[str, Any]) -> Path:
        dt = datetime.fromisoformat(event["occurred_at"].replace("Z", "+00:00"))
        etype = safe_slug(event["event_type"], max_len=40)
        rid = safe_slug(event.get("run_id"), "no-run", max_len=34)
        project = safe_slug(event.get("project_id"), "no-project", max_len=32)
        env = safe_slug(event.get("environment"), "unknown", max_len=28)
        filename = f"{event['event_id']}__{etype}__{rid}__{project}__{env}.json"
        return self.events_root / f"{dt.year:04d}" / f"{dt.month:02d}" / filename

    def write_event(
        self,
        event_type: str,
        *,
        run_id: Optional[str] = None,
        project_id: Optional[str] = None,
        task_family: Optional[str] = None,
        summary: Optional[str] = None,
        payload: Optional[Dict[str, Any]] = None,
        event_id: Optional[str] = None,
        occurred_at: Optional[str] = None,
        environment: Optional[str] = None,
        device_id: Optional[str] = None,
        architect_version: str = VERSION,
    ) -> Dict[str, Any]:
        eid = event_id or new_ulid()
        event = {
            "schema_version": SCHEMA_VERSION,
            "event_id": eid,
            "occurred_at": occurred_at or now_iso(),
            "event_type": event_type,
            "architect_version": architect_version,
            "environment": environment or self.config.environment_id,
            "device_id": device_id or self.config.device_id,
            "run_id": run_id,
            "project_id": project_id,
            "task_family": normalize_token(task_family),
            "summary": (summary or "").strip()[:500],
            "payload": payload or {},
        }
        problems = validate_event(event)
        if problems:
            raise ValueError("invalid event: " + "; ".join(problems))
        path = self._event_path(event)
        atomic_write_json(path, event)
        self._ingest_file(path)
        return event

    def _ingest_file(self, path: Path) -> Optional[Dict[str, Any]]:
        if path.name.startswith(".tmp-") or path.suffix.lower() != ".json":
            return None
        try:
            rel_path = path.relative_to(self.root)
        except ValueError:
            # self.root is resolved; on Windows a caller may pass the same file through an
            # 8.3 short path (e.g. RUNNER~1) or another unresolved spelling.
            rel_path = path.resolve().relative_to(self.root)
        rel = str(rel_path).replace("\\", "/")
        if self.conn.execute("SELECT 1 FROM seen_files WHERE relpath=?", (rel,)).fetchone():
            return None
        try:
            event = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None
        required = {"event_id", "event_type", "occurred_at", "schema_version", "payload"}
        if not required.issubset(event):
            return None
        # Drive may permit duplicate filenames/objects. event_id is the semantic dedupe key.
        if self.conn.execute("SELECT 1 FROM events WHERE event_id=?", (event["event_id"],)).fetchone():
            stat = path.stat()
            self.conn.execute(
                "INSERT OR IGNORE INTO seen_files(relpath,event_id,size,mtime_ns,ingested_at) VALUES(?,?,?,?,?)",
                (rel, event["event_id"], stat.st_size, stat.st_mtime_ns, now_iso()),
            )
            self.conn.commit()
            return event
        self.conn.execute(
            """INSERT INTO events(event_id,schema_version,event_type,occurred_at,run_id,project_id,task_family,
               environment,device_id,summary,payload_json,architect_version,source_relpath) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                event["event_id"], event.get("schema_version", "1.0"), event["event_type"], event["occurred_at"],
                event.get("run_id"), event.get("project_id"), normalize_token(event.get("task_family")),
                event.get("environment"), event.get("device_id"), event.get("summary", ""),
                json.dumps(event.get("payload", {}), ensure_ascii=False, separators=(",", ":")),
                event.get("architect_version"), rel,
            ),
        )
        stat = path.stat()
        self.conn.execute(
            "INSERT INTO seen_files(relpath,event_id,size,mtime_ns,ingested_at) VALUES(?,?,?,?,?)",
            (rel, event["event_id"], stat.st_size, stat.st_mtime_ns, now_iso()),
        )
        self._project_event(event)
        self.conn.commit()
        return event

    def scan_new_events(self) -> int:
        count = 0
        if not self.events_root.exists():
            return 0
        # Sorted for determinism only: projection must not depend on arrival order.
        for path in sorted(self.events_root.rglob("*.json")):
            if path.name.startswith(".tmp-"):
                continue
            before = self.conn.total_changes
            self._ingest_file(path)
            if self.conn.total_changes > before:
                count += 1
        return count

    def rebuild_cache(self) -> int:
        self.conn.close()
        for suffix in ("", "-wal", "-shm"):
            Path(f"{self.cache_path}{suffix}").unlink(missing_ok=True)
        self.conn = sqlite3.connect(str(self.cache_path), timeout=30)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.execute("PRAGMA busy_timeout=30000")
        self.conn.executescript(CACHE_SCHEMA)
        self._stamp_meta()
        return self.scan_new_events()

    def _reproject_run(self, rid: str) -> None:
        """Derive mutable run state from every event of the run seen so far.

        Shared Vault events can arrive in any order (sync delay, another device,
        a cache rebuild), so the state must not depend on ingestion order.
        """
        run_meta = self.conn.execute("SELECT architect_version FROM run_state WHERE run_id=?", (rid,)).fetchone()
        if not run_meta:
            return  # no run.started seen yet; it reprojects when it arrives
        first_recommended = recommended = actual = last_reroute = closed_at = None
        first_exec_occurred_at: Optional[str] = None
        rec_events_meta: List[Dict[str, Any]] = []
        reroute_objs: List[Dict[str, Any]] = []
        reroute_count = 0
        closed_events: List[Dict[str, Any]] = []
        timeline_events: List[Dict[str, Any]] = []
        closed_payload: Dict[str, Any] = {}
        closed_arch_version = run_meta["architect_version"]
        updated = None
        for r in self.conn.execute(
                "SELECT event_id,event_type,occurred_at,payload_json,architect_version FROM events WHERE run_id=? "
                "AND event_id NOT IN (SELECT target_event_id FROM retractions) ORDER BY occurred_at,event_id", (rid,)):
            etype, ts = r["event_type"], r["occurred_at"]
            updated = ts if updated is None or ts > updated else updated
            if etype == "run.recommended":
                if first_recommended is None:
                    first_recommended = r["payload_json"]
                recommended = r["payload_json"]
                rec_events_meta.append({
                    "event_id": r["event_id"], "occurred_at": ts,
                    "payload": json.loads(r["payload_json"] or "{}"),
                })
            elif etype == "run.execution":
                if first_exec_occurred_at is None:
                    first_exec_occurred_at = ts
                actual = r["payload_json"]
                timeline_events.append({
                    "event_id": r["event_id"], "event_type": etype, "occurred_at": ts,
                    "payload": json.loads(r["payload_json"] or "{}"),
                })
            elif etype == "run.rerouted":
                last_reroute = r["payload_json"]
                reroute_objs.append(json.loads(r["payload_json"] or "{}"))
                reroute_count += 1
            elif etype == "run.closed":
                closed_at = ts
                closed_payload = json.loads(r["payload_json"] or "{}")
                closed_arch_version = r["architect_version"] or closed_arch_version
                closed_events.append({
                    "event_id": r["event_id"],
                    "occurred_at": ts,
                    "payload": closed_payload,
                })
                timeline_events.append({
                    "event_id": r["event_id"], "event_type": etype, "occurred_at": ts,
                    "payload": closed_payload,
                })
        if closed_at:
            status = "CLOSED"
            raw_outcome = str(closed_payload.get("outcome", "OUTCOME_UNKNOWN")).upper()
            if raw_outcome not in ALLOWED_OUTCOMES:
                raw_outcome = "OUTCOME_UNKNOWN"
        else:
            status, raw_outcome = "OPEN", "PENDING"
        rec_obj = json.loads(first_recommended) if first_recommended else None
        exe_obj = json.loads(actual) if actual else None
        cited_eids = set()
        for src in ([rec_obj] if isinstance(rec_obj, dict) else []) + reroute_objs:
            for lc in (src.get("prior_lessons_consulted") or []):
                if isinstance(lc, dict) and _non_empty_str(lc.get("source_event_id")):
                    cited_eids.add(lc["source_event_id"])
        vault_lesson_index: Optional[Dict[str, Dict[str, Any]]] = None
        if cited_eids:
            vault_lesson_index = {}
            for ceid in cited_eids:
                retracted_row = self.conn.execute("SELECT 1 FROM retractions WHERE target_event_id=?", (ceid,)).fetchone()
                ev_row = self.conn.execute("SELECT event_type,payload_json FROM events WHERE event_id=?", (ceid,)).fetchone()
                pl_c = json.loads(ev_row["payload_json"] or "{}") if ev_row else {}
                vault_lesson_index[ceid] = {
                    "retracted": retracted_row is not None,
                    "superseded": _is_lesson_superseded(pl_c) if ev_row else False,
                    "event_type": ev_row["event_type"] if ev_row else None,
                }
        recon = _project_run_reconciliation(
            rec_obj, exe_obj, reroute_objs,
            rec_events_meta=rec_events_meta,
            first_exec_occurred_at=first_exec_occurred_at,
            vault_lesson_index=vault_lesson_index,
        )
        folded = _fold_run_r1_dimensions(timeline_events, verification_verifier=self.verification_verifier)
        exec_st = folded["execution_status"]
        out_st = folded["output_status"]
        deliv_st = folded["delivery_status"]
        tv_summary = folded["technical_verification"]
        acc_eval = _evaluate_acceptance_state(
            outcome=raw_outcome,
            architect_version=closed_arch_version,
            closed_events=closed_events,
            recon=recon,
            run_id=rid,
            delivery_status=deliv_st,
            delivered_at=folded["delivered_at"],
            delivery_id=folded["current_delivery_id"],
            current_delivery_version=folded["delivery_version"],
            current_artifact_version=folded["current_artifact_version"],
            closed_event_contexts=folded["closed_event_contexts"],
            technical_status=tv_summary["status"],
            acceptance_verifier=self.acceptance_verifier,
        )
        tv_summary = {
            **tv_summary,
            "version_history": folded["version_history"],
            "delivery_history": folded["delivery_history"],
            "verification_history": folded["verification_history"],
            "rectification_history": folded["rectification_history"],
        }
        contradictions = list(folded["contradictions"])
        for alim in acc_eval.get("acceptance_limits") or []:
            if "contradicts" in alim or "mismatch" in alim or "before_delivery" in alim:
                if alim not in contradictions:
                    contradictions.append(alim)
        outcome = acc_eval["effective_outcome"] if closed_at else "PENDING"
        recon_status = recon["status"] if recon else None
        recon_json = json.dumps(recon, ensure_ascii=False, separators=(",", ":")) if recon else None
        tv_json = json.dumps(tv_summary, ensure_ascii=False, separators=(",", ":"))
        acc_json = json.dumps(acc_eval, ensure_ascii=False, separators=(",", ":"))
        hist_json = json.dumps(acc_eval["outcome_history"], ensure_ascii=False, separators=(",", ":"))
        ctr_json = json.dumps(contradictions, ensure_ascii=False, separators=(",", ":"))
        self.conn.execute(
            """UPDATE run_state SET status=?,outcome=?,ended_at=?,failure_mode=?,notes=?,recommended_json=?,actual_json=?,
               last_reroute_json=?,reroute_count=?,reconciliation_status=?,reconciliation_json=?,
               technical_status=?,delivery_status=?,execution_status=?,output_status=?,delivery_version=?,contradictions_json=?,
               technical_verification_json=?,acceptance_status=?,acceptance_json=?,initial_outcome=?,outcome_history_json=?,
               updated_at=COALESCE(?,updated_at) WHERE run_id=?""",
            (status, outcome, closed_at, closed_payload.get("failure_mode"), closed_payload.get("notes"),
             recommended, actual, last_reroute, reroute_count, recon_status, recon_json,
             tv_summary["status"], deliv_st, exec_st, out_st, folded["delivery_version"], ctr_json,
             tv_json, acc_eval["acceptance_status"], acc_json, acc_eval["initial_outcome"], hist_json,
             updated, rid),
        )

    def _is_retracted(self, event_id: str) -> bool:
        return self.conn.execute("SELECT 1 FROM retractions WHERE target_event_id=?", (event_id,)).fetchone() is not None

    def _reproject_all(self) -> None:
        """Rebuild every projection from the event table, skipping retracted events.

        Called when a retraction arrives, so the result is the same whether the
        retraction is ingested before or after the event it retracts.
        """
        for table in ("run_state", "environment_profiles", "resource_observations", "generic_observations"):
            self.conn.execute(f"DELETE FROM {table}")
        rows = self.conn.execute(
            "SELECT * FROM events WHERE event_type != 'event.retracted' ORDER BY occurred_at,event_id").fetchall()
        for r in rows:
            self._project_event({
                "event_id": r["event_id"], "event_type": r["event_type"], "occurred_at": r["occurred_at"],
                "run_id": r["run_id"], "project_id": r["project_id"], "task_family": r["task_family"],
                "environment": r["environment"], "device_id": r["device_id"], "summary": r["summary"],
                "architect_version": r["architect_version"], "payload": json.loads(r["payload_json"] or "{}"),
            })

    def _project_event(self, event: Dict[str, Any]) -> None:
        etype = event["event_type"]
        payload = event.get("payload") or {}
        rid = event.get("run_id")
        ts = event["occurred_at"]
        if etype == "event.retracted":
            target = payload.get("target_event_id")
            if isinstance(target, str) and target and target != event["event_id"]:
                # Keep the earliest retraction of a target so the stored row does not depend on arrival order.
                self.conn.execute(
                    """INSERT INTO retractions(target_event_id,retraction_event_id,reason,retracted_at) VALUES(?,?,?,?)
                       ON CONFLICT(target_event_id) DO UPDATE SET retraction_event_id=excluded.retraction_event_id,
                       reason=excluded.reason,retracted_at=excluded.retracted_at
                       WHERE (excluded.retracted_at, excluded.retraction_event_id) < (retractions.retracted_at, retractions.retraction_event_id)""",
                    (target, event["event_id"], payload.get("reason"), ts),
                )
                self._reproject_all()
            return
        if self._is_retracted(event["event_id"]):
            return
        if etype == "run.started" and rid:
            desc = (event.get("summary") or payload.get("description") or event.get("task_family") or event.get("project_id") or "run").strip()
            self.conn.execute(
                """INSERT INTO run_state(run_id,project_id,task_family,description,environment,device_id,architect_version,
                   status,outcome,started_at,updated_at) VALUES(?,?,?,?,?,?,?,'OPEN','PENDING',?,?)
                   ON CONFLICT(run_id) DO UPDATE SET project_id=excluded.project_id,task_family=excluded.task_family,
                   description=excluded.description,environment=excluded.environment,device_id=excluded.device_id,
                   architect_version=excluded.architect_version,updated_at=excluded.updated_at""",
                (rid, event.get("project_id"), normalize_token(event.get("task_family")), desc, event.get("environment"),
                 event.get("device_id"), event.get("architect_version"), ts, ts),
            )
            self._reproject_run(rid)
        elif etype in {"run.recommended", "run.execution", "run.rerouted", "run.closed"} and rid:
            self._reproject_run(rid)
        elif etype == "environment.profile_published":
            env_id = str(payload.get("environment_id") or event.get("environment") or "unknown")
            dev_id = str(payload.get("device_id") or event.get("device_id") or "unknown")
            env_key = str(payload.get("environment_key") or f"{safe_slug(dev_id)}__{safe_slug(env_id)}")
            caps = payload.get("capabilities") or {}
            self.conn.execute(
                """INSERT INTO environment_profiles(environment_key,device_id,environment_id,session_id,capabilities_json,last_verified,source_event_id)
                   VALUES(?,?,?,?,?,?,?) ON CONFLICT(environment_key) DO UPDATE SET device_id=excluded.device_id,
                   environment_id=excluded.environment_id,session_id=excluded.session_id,capabilities_json=excluded.capabilities_json,
                   last_verified=excluded.last_verified,source_event_id=excluded.source_event_id
                   WHERE excluded.last_verified >= environment_profiles.last_verified""",
                (env_key, dev_id, env_id, payload.get("session_id"), json.dumps(caps, ensure_ascii=False, separators=(",", ":")),
                 payload.get("last_verified") or ts, event["event_id"]),
            )
        elif etype == "capability.observed":
            oid = str(payload.get("observation_id") or event["event_id"])
            self.conn.execute(
                """INSERT OR REPLACE INTO resource_observations(observation_id,resource_id,environment_key,task_family,capability,
                   assessment,confidence,evidence_type,configuration_json,metrics_json,notes,observed_at,source_event_id)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (oid, payload.get("resource_id") or "unknown", payload.get("environment_key"), normalize_token(payload.get("task_family") or event.get("task_family")),
                 normalize_token(payload.get("capability")), payload.get("assessment"), payload.get("confidence"), payload.get("evidence_type"),
                 json.dumps(payload.get("configuration") or {}, ensure_ascii=False, separators=(",", ":")),
                 json.dumps(payload.get("metrics") or {}, ensure_ascii=False, separators=(",", ":")), payload.get("notes"),
                 payload.get("observed_at") or ts, event["event_id"]),
            )
        elif etype in {"skill.observed", "pattern.observed"}:
            oid = str(payload.get("observation_id") or event["event_id"])
            kind = "skill" if etype.startswith("skill") else "pattern"
            object_id = payload.get("skill_id") if kind == "skill" else payload.get("pattern_id")
            self.conn.execute(
                """INSERT OR REPLACE INTO generic_observations(observation_id,kind,object_id,environment_key,task_family,outcome,payload_json,observed_at,source_event_id)
                   VALUES(?,?,?,?,?,?,?,?,?)""",
                (oid, kind, object_id, payload.get("environment_key"), normalize_token(payload.get("task_family") or event.get("task_family")),
                 payload.get("outcome"), json.dumps(payload, ensure_ascii=False, separators=(",", ":")), payload.get("observed_at") or ts, event["event_id"]),
            )

    # ---------- high-level run API ----------
    def start_run(self, *, project_id: Optional[str], task_family: Optional[str], description: str,
                  parent_run_id: Optional[str] = None) -> Dict[str, Any]:
        description = (description or "").strip()
        if not description:
            raise ValueError("description is required")
        rid = f"R_{new_ulid()}"
        payload = {"description": description}
        if parent_run_id:
            payload["parent_run_id"] = parent_run_id
        event = self.write_event("run.started", run_id=rid, project_id=project_id, task_family=task_family,
                                 summary=description, payload=payload)
        return {"run_id": rid, "event_id": event["event_id"], "status": "OPEN", "outcome": "PENDING"}

    def get_run_reconciliation(self, run_id: str) -> Optional[Dict[str, Any]]:
        row = self.conn.execute("SELECT reconciliation_json FROM run_state WHERE run_id=?", (run_id,)).fetchone()
        if not row or not row["reconciliation_json"]:
            return None
        return json.loads(row["reconciliation_json"])

    def recommend(self, run_id: str, recommendation: Dict[str, Any], summary: str = "routing recommendation") -> Dict[str, Any]:
        ev = self.write_event("run.recommended", run_id=run_id, summary=summary, payload=recommendation)
        return {**ev, "reconciliation": self.get_run_reconciliation(run_id)}

    def record_execution(self, run_id: str, actual: Dict[str, Any], summary: str = "actual execution") -> Dict[str, Any]:
        ev = self.write_event("run.execution", run_id=run_id, summary=summary, payload=actual)
        return {**ev, "reconciliation": self.get_run_reconciliation(run_id)}

    def reroute(self, run_id: str, details: Dict[str, Any], summary: str = "run rerouted") -> Dict[str, Any]:
        ev = self.write_event("run.rerouted", run_id=run_id, summary=summary, payload=details)
        return {**ev, "reconciliation": self.get_run_reconciliation(run_id)}

    def _existing_run_closure_history(self, run_id: str) -> List[Dict[str, Any]]:
        self.scan_new_events()
        rows = self.conn.execute(
            "SELECT event_id,occurred_at,payload_json FROM events WHERE run_id=? AND event_type='run.closed' "
            "AND event_id NOT IN (SELECT target_event_id FROM retractions) ORDER BY occurred_at,event_id",
            (run_id,),
        ).fetchall()
        return [{"event_id": r["event_id"], "occurred_at": r["occurred_at"], "payload": json.loads(r["payload_json"] or "{}")} for r in rows]

    @staticmethod
    def _build_r1_closure_payload(
        *,
        outcome: str,
        failure_mode: Optional[str] = None,
        notes: Optional[str] = None,
        technical_verification: Optional[Dict[str, Any]] = None,
        execution_status: Optional[str] = None,
        output_produced: Optional[bool] = None,
        delivery_status: Optional[str] = None,
        delivery_id: Optional[str] = None,
        artifact_version: Optional[str] = None,
        new_delivery: bool = False,
        rectification: Optional[Dict[str, Any]] = None,
        behavioral_signals: Optional[List[str]] = None,
        acceptance: Optional[Dict[str, Any]] = None,
        feedback_kind: Optional[str] = None,
        prior_history: Optional[List[Dict[str, Any]]] = None,
        acceptance_verifier: Optional[Callable[[Dict[str, Any]], bool]] = None,
        run_id: Optional[str] = None,
        effective_delivery_status: Optional[str] = None,
    ) -> Tuple[Dict[str, Any], Optional[str]]:
        outcome = str(outcome).upper()
        if outcome not in ALLOWED_OUTCOMES:
            raise ValueError(f"invalid outcome: {outcome}; allowed={sorted(ALLOWED_OUTCOMES)}")
        history = prior_history or []
        prior_corr = any(
            str((h.get("payload") or {}).get("outcome") or "").upper() in {"MINOR_CORRECTION", "MAJOR_CORRECTION"}
            or "correction_requested" in ((h.get("payload") or {}).get("behavioral_signals") or [])
            or bool(((h.get("payload") or {}).get("acceptance") or {}).get("prior_correction_required"))
            for h in history
        )
        sigs = list(behavioral_signals or [])
        acc_in = dict(acceptance or {})
        if (prior_corr or "correction_requested" in sigs or bool(acc_in.get("prior_correction_required"))) and outcome == "FIRST_PASS_ACCEPTED":
            raise ValueError(
                "FIRST_PASS_ACCEPTED is excluded because a correction was previously required on the original delivery"
            )
        warning: Optional[str] = None
        if outcome == "FIRST_PASS_ACCEPTED":
            deliv_for_check = delivery_status or effective_delivery_status or "UNKNOWN"
            prov = acc_in.get("provenance")
            eval_res = _evaluate_acceptance_state(
                outcome=outcome,
                direct_payload={
                    "outcome": outcome,
                    "delivery_status": deliv_for_check,
                    "acceptance": acc_in,
                    "behavioral_signals": sigs,
                },
                run_id=run_id,
                delivery_status=deliv_for_check,
                delivery_id=delivery_id,
                acceptance_verifier=acceptance_verifier,
            )
            if not eval_res["human_acceptance_confirmed"]:
                if prov not in ACCEPTANCE_PROVENANCES or prov in {"none", None}:
                    acc_in["provenance"] = "unsubstantiated_self_declared"
                if not acc_in.get("provenance_limitation"):
                    acc_in["provenance_limitation"] = eval_res.get("provenance_limitation") or "no_verified_human_confirmation_provenance"
                warning = (
                    f"FIRST_PASS_ACCEPTED classified as {eval_res['acceptance_status']} "
                    f"(human_acceptance_confirmed=false; {acc_in['provenance_limitation']}); "
                    "excluded from confirmed human acceptance counters and Fast-Path promotion"
                )
        payload: Dict[str, Any] = {"outcome": outcome, "failure_mode": failure_mode, "notes": notes}
        if execution_status is not None:
            payload["execution_status"] = execution_status
        if output_produced is not None:
            payload["output_produced"] = bool(output_produced)
        if delivery_status is not None:
            payload["delivery_status"] = delivery_status
        if delivery_id is not None:
            payload["delivery_id"] = delivery_id
        if artifact_version is not None:
            payload["artifact_version"] = artifact_version
        if new_delivery:
            payload["new_delivery"] = True
        if rectification is not None:
            payload["rectification"] = rectification
        if technical_verification is not None:
            payload["technical_verification"] = technical_verification
        if behavioral_signals is not None:
            payload["behavioral_signals"] = sigs
        if acc_in:
            payload["acceptance"] = acc_in
        if feedback_kind is not None:
            payload["feedback_kind"] = feedback_kind
        return payload, warning

    def _effective_run_delivery(self, run_id: str) -> Optional[str]:
        row = self.conn.execute("SELECT delivery_status FROM run_state WHERE run_id=?", (run_id,)).fetchone()
        return row["delivery_status"] if row else None

    def close_run(
        self,
        run_id: str,
        *,
        outcome: str,
        failure_mode: Optional[str] = None,
        notes: Optional[str] = None,
        summary: str = "run closed",
        technical_verification: Optional[Dict[str, Any]] = None,
        execution_status: Optional[str] = None,
        output_produced: Optional[bool] = None,
        delivery_status: Optional[str] = None,
        delivery_id: Optional[str] = None,
        artifact_version: Optional[str] = None,
        new_delivery: bool = False,
        rectification: Optional[Dict[str, Any]] = None,
        behavioral_signals: Optional[List[str]] = None,
        acceptance: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        history = self._existing_run_closure_history(run_id)
        payload, warning = self._build_r1_closure_payload(
            outcome=outcome,
            failure_mode=failure_mode,
            notes=notes,
            technical_verification=technical_verification,
            execution_status=execution_status,
            output_produced=output_produced,
            delivery_status=delivery_status,
            delivery_id=delivery_id,
            artifact_version=artifact_version,
            new_delivery=new_delivery,
            rectification=rectification,
            behavioral_signals=behavioral_signals,
            acceptance=acceptance,
            feedback_kind="subsequent_feedback" if history else "initial_close",
            prior_history=history,
            acceptance_verifier=self.acceptance_verifier,
            run_id=run_id,
            effective_delivery_status=self._effective_run_delivery(run_id),
        )
        ev = self.write_event("run.closed", run_id=run_id, summary=summary, payload=payload)
        out = {**ev, "reconciliation": self.get_run_reconciliation(run_id)}
        if warning:
            out["acceptance_warning"] = warning
        return out

    def record_feedback(
        self,
        run_id: str,
        *,
        outcome: Optional[str] = None,
        failure_mode: Optional[str] = None,
        notes: Optional[str] = None,
        execution_status: Optional[str] = None,
        output_produced: Optional[bool] = None,
        delivery_status: Optional[str] = None,
        delivery_id: Optional[str] = None,
        artifact_version: Optional[str] = None,
        new_delivery: bool = False,
        technical_verification: Optional[Dict[str, Any]] = None,
        rectification: Optional[Dict[str, Any]] = None,
        behavioral_signals: Optional[List[str]] = None,
        acceptance: Optional[Dict[str, Any]] = None,
        scope_extension: bool = False,
        summary: str = "subsequent user feedback",
    ) -> Dict[str, Any]:
        """Append immutable subsequent feedback (confirmation, correction, rejection, rectification, or new delivery)."""
        self.scan_new_events()
        if not self.conn.execute("SELECT 1 FROM run_state WHERE run_id=?", (run_id,)).fetchone():
            raise ValueError(f"run {run_id!r} not found in Vault")
        history = self._existing_run_closure_history(run_id)
        sigs = list(behavioral_signals or [])
        if scope_extension and "scope_extension_requested" not in sigs:
            sigs.append("scope_extension_requested")
        eff_outcome = str(outcome).upper() if outcome else "OUTCOME_UNKNOWN"
        payload, warning = self._build_r1_closure_payload(
            outcome=eff_outcome,
            failure_mode=failure_mode,
            notes=notes,
            technical_verification=technical_verification,
            execution_status=execution_status,
            output_produced=output_produced,
            delivery_status=delivery_status,
            delivery_id=delivery_id,
            artifact_version=artifact_version,
            new_delivery=new_delivery,
            rectification=rectification,
            behavioral_signals=sigs if sigs else None,
            acceptance=acceptance,
            feedback_kind="subsequent_feedback",
            prior_history=history,
            acceptance_verifier=self.acceptance_verifier,
            run_id=run_id,
            effective_delivery_status=self._effective_run_delivery(run_id),
        )
        if scope_extension:
            payload["scope_extension"] = True
        ev = self.write_event("run.closed", run_id=run_id, summary=summary, payload=payload)
        row = self.conn.execute(
            "SELECT outcome,initial_outcome,acceptance_status,acceptance_json,technical_status,delivery_status,execution_status,output_status,delivery_version,contradictions_json FROM run_state WHERE run_id=?",
            (run_id,),
        ).fetchone()
        out: Dict[str, Any] = {
            **ev,
            "reconciliation": self.get_run_reconciliation(run_id),
            "projected_state": {
                "outcome": row["outcome"] if row else eff_outcome,
                "initial_outcome": row["initial_outcome"] if row else None,
                "acceptance_status": row["acceptance_status"] if row else None,
                "technical_status": row["technical_status"] if row else None,
                "delivery_status": row["delivery_status"] if row else None,
                "execution_status": row["execution_status"] if row else None,
                "output_status": row["output_status"] if row else None,
                "delivery_version": row["delivery_version"] if row else 1,
                "contradictions": json.loads(row["contradictions_json"] or "[]") if row else [],
                "acceptance": json.loads(row["acceptance_json"] or "{}") if row else {},
            },
        }
        if warning:
            out["acceptance_warning"] = warning
        return out

    def pending(self, *, project_id: Optional[str] = None, task_family: Optional[str] = None,
                environment: Optional[str] = None, limit: int = 20) -> List[Dict[str, Any]]:
        self.scan_new_events()
        clauses = ["status='OPEN'"]
        params: List[Any] = []
        if project_id:
            clauses.append("lower(project_id)=lower(?)"); params.append(project_id)
        if task_family:
            clauses.append("lower(task_family)=lower(?)"); params.append(normalize_token(task_family))
        if environment:
            clauses.append("lower(environment)=lower(?)"); params.append(environment)
        sql = f"SELECT run_id,started_at,project_id,task_family,environment,device_id,description FROM run_state WHERE {' AND '.join(clauses)} ORDER BY started_at DESC LIMIT ?"
        params.append(limit)
        return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    def close_latest(
        self,
        *,
        outcome: str,
        project_id: Optional[str] = None,
        task_family: Optional[str] = None,
        environment: Optional[str] = None,
        failure_mode: Optional[str] = None,
        notes: Optional[str] = None,
        technical_verification: Optional[Dict[str, Any]] = None,
        execution_status: Optional[str] = None,
        delivery_status: Optional[str] = None,
        behavioral_signals: Optional[List[str]] = None,
        acceptance: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        rows = self.pending(project_id=project_id, task_family=task_family, environment=environment, limit=1)
        if not rows:
            raise ValueError("no pending run matches the requested scope")
        rid = rows[0]["run_id"]
        closed = self.close_run(
            rid,
            outcome=outcome,
            failure_mode=failure_mode,
            notes=notes,
            technical_verification=technical_verification,
            execution_status=execution_status,
            delivery_status=delivery_status,
            behavioral_signals=behavioral_signals,
            acceptance=acceptance,
        )
        out = {**rows[0], "status": "CLOSED", "outcome": outcome.upper(), "reconciliation": self.get_run_reconciliation(rid)}
        if "acceptance_warning" in closed:
            out["acceptance_warning"] = closed["acceptance_warning"]
        return out

    # ---------- retractions ----------
    def retract(self, target_event_id: str, *, reason: str) -> Dict[str, Any]:
        """Exclude one event from every view by writing a new event; the original file is never touched."""
        reason = (reason or "").strip()
        if not reason:
            raise ValueError("a reason is required to retract an event")
        self.scan_new_events()
        row = self.conn.execute("SELECT event_type FROM events WHERE event_id=?", (target_event_id,)).fetchone()
        if not row:
            raise ValueError(f"event {target_event_id} is not in this Vault (or has not synced here yet): nothing retracted")
        if row["event_type"] == "event.retracted":
            raise ValueError("a retraction cannot be retracted")
        existing = self.conn.execute("SELECT * FROM retractions WHERE target_event_id=?", (target_event_id,)).fetchone()
        if existing:
            return {"already_retracted": True, **dict(existing)}
        event = self.write_event(
            "event.retracted", summary=f"retracted {row['event_type']} {target_event_id}: {reason}"[:500],
            payload={"target_event_id": target_event_id, "target_event_type": row["event_type"], "reason": reason[:1000]},
        )
        return {"already_retracted": False, "target_event_id": target_event_id, "target_event_type": row["event_type"],
                "retraction_event_id": event["event_id"], "reason": reason[:1000]}

    def retractions(self) -> List[Dict[str, Any]]:
        self.scan_new_events()
        rows = self.conn.execute(
            """SELECT r.target_event_id, e.event_type AS target_event_type, r.reason, r.retracted_at, r.retraction_event_id
               FROM retractions r LEFT JOIN events e ON e.event_id = r.target_event_id ORDER BY r.retracted_at""").fetchall()
        return [dict(r) for r in rows]

    # ---------- environment capability profiles ----------
    def publish_environment_profile(self, capabilities: Dict[str, Any], *, session_id: Optional[str] = None,
                                    last_verified: Optional[str] = None, summary: Optional[str] = None) -> Dict[str, Any]:
        payload = {
            "environment_key": self.config.environment_key,
            "device_id": self.config.device_id,
            "environment_id": self.config.environment_id,
            "session_id": session_id,
            "last_verified": last_verified or now_iso(),
            "capabilities": capabilities,
        }
        return self.write_event("environment.profile_published", summary=summary or f"capability profile {self.config.environment_key}", payload=payload)

    def environment_profiles(self) -> List[Dict[str, Any]]:
        self.scan_new_events()
        rows = self.conn.execute("SELECT * FROM environment_profiles ORDER BY last_verified DESC").fetchall()
        out = []
        for r in rows:
            d = dict(r); d["capabilities"] = json.loads(d.pop("capabilities_json"))
            out.append(d)
        return out

    # ---------- learning observations ----------
    def observe_capability(self, *, resource_id: str, task_family: Optional[str], capability: str,
                           assessment: str, confidence: str, evidence_type: str,
                           configuration: Optional[Dict[str, Any]] = None,
                           metrics: Optional[Dict[str, Any]] = None,
                           notes: Optional[str] = None,
                           environment_key: Optional[str] = None,
                           applies_when: Optional[str] = None,
                           outcome: Optional[str] = None,
                           technical_verification: Optional[Dict[str, Any]] = None,
                           acceptance: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "observation_id": f"O_{new_ulid()}",
            "resource_id": resource_id,
            "environment_key": environment_key or self.config.environment_key,
            "task_family": normalize_token(task_family),
            "capability": normalize_token(capability),
            "assessment": assessment,
            "confidence": confidence,
            "evidence_type": evidence_type,
            "configuration": configuration or {},
            "metrics": metrics or {},
            "notes": notes,
            "observed_at": now_iso(),
        }
        if outcome:
            payload["outcome"] = outcome
        if applies_when:
            payload["applies_when"] = applies_when
        if technical_verification is not None:
            payload["technical_verification"] = technical_verification
        if acceptance is not None:
            payload["acceptance"] = acceptance
        return self.write_event("capability.observed", task_family=task_family,
                                summary=f"{resource_id}: {capability}={assessment}", payload=payload)

    def _generic_payload(self, prefix: str, id_key: str, object_id: str, version: str, task_family: Optional[str],
                         outcome: str, metrics: Optional[Dict[str, Any]], notes: Optional[str],
                         environment_key: Optional[str], applies_when: Optional[str],
                         technical_verification: Optional[Dict[str, Any]] = None,
                         behavioral_signals: Optional[List[str]] = None,
                         acceptance: Optional[Dict[str, Any]] = None) -> Tuple[Dict[str, Any], Optional[str]]:
        # The event header records who writes; environment_key names the environment the observation is about.
        acc_in = dict(acceptance or {})
        warning: Optional[str] = None
        if str(outcome or "").upper() == "FIRST_PASS_ACCEPTED":
            prov = acc_in.get("provenance")
            eval_res = _evaluate_acceptance_state(
                outcome=outcome,
                direct_payload={"outcome": outcome, "acceptance": acc_in, "behavioral_signals": list(behavioral_signals or [])},
                is_observation=True,
                acceptance_verifier=self.acceptance_verifier,
            )
            if not eval_res["human_acceptance_confirmed"]:
                if prov not in ACCEPTANCE_PROVENANCES or prov in {"none", None}:
                    acc_in["provenance"] = "unsubstantiated_self_declared"
                if not acc_in.get("provenance_limitation"):
                    acc_in["provenance_limitation"] = eval_res.get("provenance_limitation") or "pattern_or_skill_FIRST_PASS_ACCEPTED_without_verified_human_provenance"
                warning = (
                    f"FIRST_PASS_ACCEPTED on observation classified as {eval_res['acceptance_status']} "
                    f"({acc_in['provenance_limitation']}); Fast-Path promotion blocked"
                )
        payload: Dict[str, Any] = {
            "observation_id": f"{prefix}_{new_ulid()}",
            id_key: object_id,
            "version": version,
            "environment_key": (environment_key or "").strip() or self.config.environment_key,
            "task_family": normalize_token(task_family),
            "outcome": outcome,
            "metrics": metrics or {},
            "notes": notes,
            "observed_at": now_iso(),
        }
        if applies_when:
            payload["applies_when"] = applies_when
        if technical_verification is not None:
            payload["technical_verification"] = technical_verification
        if behavioral_signals is not None:
            payload["behavioral_signals"] = list(behavioral_signals)
        if acc_in:
            payload["acceptance"] = acc_in
        return payload, warning

    def observe_skill(self, *, skill_id: str, version: str, task_family: Optional[str], outcome: str,
                      metrics: Optional[Dict[str, Any]] = None, notes: Optional[str] = None,
                      environment_key: Optional[str] = None, applies_when: Optional[str] = None,
                      technical_verification: Optional[Dict[str, Any]] = None,
                      behavioral_signals: Optional[List[str]] = None,
                      acceptance: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        payload, warning = self._generic_payload(
            "SO", "skill_id", skill_id, version, task_family, outcome, metrics, notes,
            environment_key, applies_when, technical_verification, behavioral_signals, acceptance,
        )
        ev = self.write_event("skill.observed", task_family=task_family, summary=f"skill {skill_id} {outcome}", payload=payload)
        if warning:
            ev = {**ev, "acceptance_warning": warning}
        return ev

    def observe_pattern(self, *, pattern_id: str, version: str, task_family: Optional[str], outcome: str,
                        metrics: Optional[Dict[str, Any]] = None, notes: Optional[str] = None,
                        environment_key: Optional[str] = None, applies_when: Optional[str] = None,
                        technical_verification: Optional[Dict[str, Any]] = None,
                        behavioral_signals: Optional[List[str]] = None,
                        acceptance: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        payload, warning = self._generic_payload(
            "PO", "pattern_id", pattern_id, version, task_family, outcome, metrics, notes,
            environment_key, applies_when, technical_verification, behavioral_signals, acceptance,
        )
        ev = self.write_event("pattern.observed", task_family=task_family, summary=f"pattern {pattern_id} {outcome}", payload=payload)
        if warning:
            ev = {**ev, "acceptance_warning": warning}
        return ev

    # ---------- reading observations back ----------
    @staticmethod
    def _lesson_fields(payload: Dict[str, Any]) -> Dict[str, Any]:
        lesson = parse_lesson_notes(payload.get("notes"))
        return {"applies_when": payload.get("applies_when") or lesson.get("applies_when"),
                "lesson": lesson, "notes": payload.get("notes")}

    def _env_filter(self, column: str, environment_key: Optional[str], clauses: List[str], params: List[Any]) -> None:
        if environment_key:
            clauses.append(f"lower({column})=lower(?)"); params.append(environment_key)

    def resource_observations(self, *, task_family: Optional[str] = None, capability: Optional[str] = None,
                              environment_key: Optional[str] = None, limit: int = 5) -> List[Dict[str, Any]]:
        clauses, params = ["1=1"], []  # type: List[str], List[Any]
        if task_family:
            clauses.append("o.task_family=?"); params.append(normalize_token(task_family))
        if capability:
            clauses.append("o.capability=?"); params.append(normalize_token(capability))
        self._env_filter("o.environment_key", environment_key, clauses, params)
        rows = self.conn.execute(
            f"""SELECT o.resource_id,o.environment_key,o.task_family,o.capability,o.assessment,o.confidence,o.evidence_type,
                       o.observed_at,o.configuration_json,o.metrics_json,o.source_event_id,
                       e.payload_json AS event_payload,e.environment AS recorded_environment,e.device_id AS recorded_device,
                       e.architect_version AS recorded_arch_version
                FROM resource_observations o LEFT JOIN events e ON e.event_id=o.source_event_id
                WHERE {' AND '.join(clauses)} ORDER BY o.observed_at DESC, o.observation_id DESC LIMIT ?""",
            (*params, limit)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            payload = json.loads(d.pop("event_payload") or "{}")
            arch_v = d.pop("recorded_arch_version", None)
            d["configuration"] = json.loads(d.pop("configuration_json") or "{}")
            d["metrics"] = json.loads(d.pop("metrics_json") or "{}")
            d["recorded_by"] = {"environment": d.pop("recorded_environment"), "device_id": d.pop("recorded_device")}
            d.update(self._lesson_fields(payload))
            if payload.get("acceptance") is not None or payload.get("technical_verification") is not None:
                d.update(self._lesson_observation_r1_fields(
                    {**payload, "outcome": payload.get("outcome") or "OUTCOME_UNKNOWN"},
                    architect_version=arch_v,
                    acceptance_verifier=self.acceptance_verifier,
                    verification_verifier=self.verification_verifier,
                ))
            out.append(d)
        return out

    @staticmethod
    def _lesson_observation_r1_fields(
        payload: Dict[str, Any],
        *,
        architect_version: Optional[str] = None,
        acceptance_verifier: Optional[Callable[[Dict[str, Any]], bool]] = None,
        verification_verifier: Optional[Callable[[Dict[str, Any]], bool]] = None,
    ) -> Dict[str, Any]:
        _, _, tv_summary, _ = _extract_execution_delivery_verification(
            None, direct_payload=payload, verification_verifier=verification_verifier
        )
        acc_eval = _evaluate_acceptance_state(
            outcome=payload.get("outcome"),
            architect_version=architect_version,
            direct_payload=payload,
            delivery_status=payload.get("delivery_status"),
            technical_status=tv_summary.get("status"),
            is_observation=True,
            acceptance_verifier=acceptance_verifier,
        )
        return {
            "technical_verification": tv_summary,
            "technical_verified": bool(tv_summary.get("verified")),
            "acceptance_status": acc_eval["acceptance_status"],
            "acceptance_provenance": acc_eval["provenance"],
            "provenance_verified": acc_eval["provenance_verified"],
            "trust_boundary": acc_eval["trust_boundary"],
            "reliability_tier": acc_eval["reliability_tier"],
            "human_acceptance_confirmed": acc_eval["human_acceptance_confirmed"],
            "confirmed_first_pass": acc_eval["confirmed_first_pass"],
            "behavioral_signals": acc_eval["behavioral_signals"],
            "provenance_limitation": acc_eval["provenance_limitation"],
        }

    def generic_observations(self, kind: str, *, task_family: Optional[str] = None,
                             environment_key: Optional[str] = None, limit: int = 5) -> List[Dict[str, Any]]:
        """Pattern or skill observations still in effect (retracted ones are never projected)."""
        clauses, params = ["g.kind=?"], [kind]  # type: List[str], List[Any]
        if task_family:
            clauses.append("g.task_family=?"); params.append(normalize_token(task_family))
        self._env_filter("g.environment_key", environment_key, clauses, params)
        rows = self.conn.execute(
            f"""SELECT g.observation_id,g.object_id,g.environment_key,g.task_family,g.outcome,g.payload_json,g.observed_at,
                       g.source_event_id,e.environment AS recorded_environment,e.device_id AS recorded_device,
                       e.architect_version AS recorded_arch_version
                FROM generic_observations g LEFT JOIN events e ON e.event_id=g.source_event_id
                WHERE {' AND '.join(clauses)} ORDER BY g.observed_at DESC, g.observation_id DESC LIMIT ?""",
            (*params, limit)).fetchall()
        out = []
        for r in rows:
            payload = json.loads(r["payload_json"] or "{}")
            item = {"kind": kind, f"{kind}_id": r["object_id"], "version": payload.get("version"),
                    "outcome": r["outcome"], "environment_key": r["environment_key"], "task_family": r["task_family"],
                    "metrics": payload.get("metrics") or {}, "observed_at": r["observed_at"],
                    "observation_id": r["observation_id"], "source_event_id": r["source_event_id"],
                    "recorded_by": {"environment": r["recorded_environment"], "device_id": r["recorded_device"]}}
            item.update(self._lesson_fields(payload))
            item.update(self._lesson_observation_r1_fields(
                payload,
                architect_version=r["recorded_arch_version"],
                acceptance_verifier=self.acceptance_verifier,
                verification_verifier=self.verification_verifier,
            ))
            is_sup = _is_lesson_superseded(item)
            item["superseded"] = is_sup
            item["usable_as_current_evidence"] = not is_sup
            out.append(item)
        return out

    # ---------- compact views ----------
    def _atomic_index(self, name: str, data: Any) -> Path:
        path = self.index_root / name
        atomic_write_json(path, data, replace_existing=True)
        return path

    def compact(self, recent_limit: int = 100) -> Dict[str, Any]:
        new_count = self.scan_new_events()
        pending = self.pending(limit=1000)
        recent = []
        for r in self.conn.execute(
            "SELECT run_id,project_id,task_family,environment,device_id,description,status,outcome,started_at,ended_at,updated_at,failure_mode,notes,reroute_count,reconciliation_status,reconciliation_json,actual_json,technical_status,delivery_status,execution_status,output_status,delivery_version,contradictions_json,technical_verification_json,acceptance_status,acceptance_json,initial_outcome,outcome_history_json FROM run_state ORDER BY updated_at DESC LIMIT ?",
            (recent_limit,)).fetchall():
            item = dict(r)
            recon_obj = json.loads(item.pop("reconciliation_json") or "{}")
            item["telemetry_verification"] = recon_obj.get("telemetry_verification") if isinstance(recon_obj, dict) else None
            item["strategy_reconciliation"] = recon_obj.get("strategy_reconciliation") if isinstance(recon_obj, dict) else None
            actual_obj = json.loads(item.pop("actual_json") or "{}")
            ver = actual_obj.get("verification_results") if isinstance(actual_obj, dict) else None
            if not item.get("execution_status") and isinstance(ver, dict) and ver.get("execution_status"):
                item["execution_status"] = ver.get("execution_status")
            item["user_acceptance"] = ver.get("user_acceptance") if isinstance(ver, dict) else None
            item["contradictions"] = json.loads(item.pop("contradictions_json") or "[]")
            tv_obj = json.loads(item.pop("technical_verification_json") or "{}")
            acc_obj = json.loads(item.pop("acceptance_json") or "{}")
            item["technical_verification"] = tv_obj if tv_obj else None
            item["acceptance"] = acc_obj if acc_obj else None
            item["human_acceptance_confirmed"] = bool(acc_obj.get("human_acceptance_confirmed")) if isinstance(acc_obj, dict) else False
            item["confirmed_first_pass"] = bool(acc_obj.get("confirmed_first_pass")) if isinstance(acc_obj, dict) else False
            item["acceptance_provenance"] = acc_obj.get("provenance") if isinstance(acc_obj, dict) else None
            item["provenance_verified"] = bool(acc_obj.get("provenance_verified")) if isinstance(acc_obj, dict) else False
            item["trust_boundary"] = acc_obj.get("trust_boundary") if isinstance(acc_obj, dict) else None
            item["reliability_tier"] = acc_obj.get("reliability_tier") if isinstance(acc_obj, dict) else None
            item["behavioral_signals"] = acc_obj.get("behavioral_signals") or [] if isinstance(acc_obj, dict) else []
            item["outcome_history"] = json.loads(item.pop("outcome_history_json") or "[]")
            recent.append(item)
        envs = self.environment_profiles()
        # Compact views: latest 200 observations each, deliberately not a giant registry dump.
        caps = self.resource_observations(limit=200)
        lessons = self.generic_observations("pattern", limit=200) + self.generic_observations("skill", limit=200)
        paths = {
            "pending": str(self._atomic_index("pending.json", pending)),
            "recent_runs": str(self._atomic_index("recent-runs.json", recent)),
            "environments": str(self._atomic_index("environments.json", envs)),
            "capabilities": str(self._atomic_index("capability-view.json", caps)),
            "patterns": str(self._atomic_index("patterns.json", lessons)),
        }
        meta = {"schema_version": "0.4", "generated_at": now_iso(), "new_events_ingested": new_count,
                "event_count": self.conn.execute("SELECT COUNT(*) FROM events").fetchone()[0],
                "run_count": self.conn.execute("SELECT COUNT(*) FROM run_state").fetchone()[0],
                "retracted_count": self.conn.execute("SELECT COUNT(*) FROM retractions").fetchone()[0],
                "indexes": sorted(Path(v).name for v in paths.values())}
        self._atomic_index("manifest.json", meta)
        return {"ok": True, "meta": meta, "paths": paths}

    def query_context(self, *, task_family: Optional[str] = None, capability: Optional[str] = None,
                      current_environment_only: bool = False, environment_key: Optional[str] = None,
                      limit: int = 5, query: Optional[str] = None, include_device: bool = False,
                      full_profiles: bool = False, include_superseded: bool = False) -> Dict[str, Any]:
        """Compact evidence for a decision.

        Observations are filtered by the environment they apply to: ``environment_key``
        when given, otherwise the current environment when ``current_environment_only``
        is set. Runs are filtered by the environment (and device when known) that ran them.
        """
        self.scan_new_events()
        tf = normalize_token(task_family)
        run_clauses = ["1=1"]; run_params: List[Any] = []
        if tf:
            run_clauses.append("task_family=?"); run_params.append(tf)
        if current_environment_only:
            run_clauses.append("lower(environment)=lower(?)"); run_params.append(self.config.environment_id)
            run_clauses.append("(device_id IS NULL OR lower(device_id)=lower(?))"); run_params.append(self.config.device_id)
        runs = []
        for r in self.conn.execute(
            f"SELECT run_id,project_id,task_family,environment,device_id,description,outcome,failure_mode,notes,reroute_count,reconciliation_status,reconciliation_json,technical_status,delivery_status,execution_status,output_status,delivery_version,contradictions_json,technical_verification_json,acceptance_status,acceptance_json,initial_outcome,outcome_history_json,updated_at FROM run_state WHERE {' AND '.join(run_clauses)} ORDER BY updated_at DESC LIMIT ?",
            (*run_params, limit)).fetchall():
            rd = dict(r)
            rj = json.loads(rd.pop("reconciliation_json") or "{}")
            aj = json.loads(rd.pop("acceptance_json") or "{}")
            tvj = json.loads(rd.pop("technical_verification_json") or "{}")
            rd["telemetry_verification"] = rj.get("telemetry_verification") if isinstance(rj, dict) else None
            rd["strategy_reconciliation"] = rj.get("strategy_reconciliation") if isinstance(rj, dict) else None
            rd["technical_verification"] = tvj if tvj else None
            rd["contradictions"] = json.loads(rd.pop("contradictions_json") or "[]")
            rd["human_acceptance_confirmed"] = bool(aj.get("human_acceptance_confirmed")) if isinstance(aj, dict) else False
            rd["confirmed_first_pass"] = bool(aj.get("confirmed_first_pass")) if isinstance(aj, dict) else False
            rd["acceptance_provenance"] = aj.get("provenance") if isinstance(aj, dict) else None
            rd["provenance_verified"] = bool(aj.get("provenance_verified")) if isinstance(aj, dict) else False
            rd["trust_boundary"] = aj.get("trust_boundary") if isinstance(aj, dict) else None
            rd["reliability_tier"] = aj.get("reliability_tier") if isinstance(aj, dict) else None
            rd["behavioral_signals"] = aj.get("behavioral_signals") or [] if isinstance(aj, dict) else []
            rd["outcome_history"] = json.loads(rd.pop("outcome_history_json") or "[]")
            runs.append(rd)
        obs_env = environment_key or (self.config.environment_key if current_environment_only else None)
        observations = self.resource_observations(task_family=tf, capability=capability, environment_key=obs_env, limit=limit)
        patterns = self.generic_observations("pattern", task_family=tf, environment_key=obs_env, limit=limit)
        skills = self.generic_observations("skill", task_family=tf, environment_key=obs_env, limit=limit)
        all_lessons = self.generic_observations("pattern", limit=500) + self.generic_observations("skill", limit=500)
        excluded_superseded: List[Dict[str, Any]] = []
        env_lessons = _group_environment_lessons(
            all_lessons,
            target_environment_key=obs_env or self.config.environment_key,
            target_device_id=self.config.device_id,
            capability=capability,
            query=query,
            include_device=include_device,
            limit=limit,
            include_superseded=include_superseded,
            excluded_out=excluded_superseded,
        )
        all_closed = []
        for r in self.conn.execute(
            f"SELECT task_family,outcome,reconciliation_status,reconciliation_json,technical_status,delivery_status,execution_status,output_status,acceptance_status,acceptance_json FROM run_state WHERE status='CLOSED'" + (" AND task_family=?" if tf else ""),
            (tf,) if tf else ()).fetchall():
            cd = dict(r)
            rj = json.loads(cd.pop("reconciliation_json") or "{}")
            aj = json.loads(cd.pop("acceptance_json") or "{}")
            cd["telemetry_verification"] = rj.get("telemetry_verification") if isinstance(rj, dict) else None
            cd["human_acceptance_confirmed"] = bool(aj.get("human_acceptance_confirmed")) if isinstance(aj, dict) else False
            cd["confirmed_first_pass"] = bool(aj.get("confirmed_first_pass")) if isinstance(aj, dict) else False
            cd["acceptance_provenance"] = aj.get("provenance") if isinstance(aj, dict) else None
            cd["behavioral_signals"] = aj.get("behavioral_signals") or [] if isinstance(aj, dict) else []
            all_closed.append(cd)
        eval_counts = _compute_evaluative_run_counts(all_closed)
        current_key = self.config.environment_key
        row = self.conn.execute("SELECT * FROM environment_profiles WHERE environment_key=?", (current_key,)).fetchone()
        current_profile = None
        if row:
            current_profile = dict(row); current_profile["capabilities"] = json.loads(current_profile.pop("capabilities_json"))
        alternates = []
        for e in self.environment_profiles():
            if e["environment_key"] != current_key:
                alternates.append(e if full_profiles else _summarize_env_profile(e))
            if len(alternates) >= limit:
                break
        return {
            "current_environment": current_profile,
            "relevant_runs": runs,
            "resource_observations": observations,
            "pattern_observations": patterns,
            "skill_observations": skills,
            "environment_lessons": env_lessons,
            "excluded_superseded_lessons": excluded_superseded,
            "evaluative_run_counts": eval_counts,
            "known_alternate_environments": alternates,
        }

    def _identity_hint(self) -> Dict[str, Any]:
        hint = host_environment_hint()
        if not hint:
            return {"host_hint": None}
        out: Dict[str, Any] = {"host_hint": hint}
        suggested = hint["suggested_environment_id"]
        if suggested and suggested != self.config.environment_id:
            out["identity_note"] = (f"environment_id is '{self.config.environment_id}' but the host looks like '{suggested}'; "
                                    f"if this is {suggested}, pass --environment-id {suggested} or set AWA_ENVIRONMENT_ID")
        return out

    def status(self) -> Dict[str, Any]:
        self.scan_new_events()
        eff_iso = self.isolated_root
        cfg_p = Path(self.config.config_path).resolve()
        if eff_iso is not None:
            cfg_sel_mode = "ISOLATED_PERIMETER"
        elif not _is_within_dir(cfg_p, default_global_home()):
            cfg_sel_mode = "ALTERNATIVE_CONFIG"
        else:
            cfg_sel_mode = "GLOBAL_DEFAULT"
        return {
            "version": VERSION,
            "mode": self.config.mode,
            "shared_provider": self.config.shared_provider,
            "config_path": str(cfg_p),
            "config_selection_mode": cfg_sel_mode,
            "vault_root": str(self.root),
            "index_root": str(self.index_root),
            "cache_db": str(self.cache_path),
            "read_only": False,
            "isolation_mode": "ISOLATED" if eff_iso is not None else "ORDINARY",
            "isolated_root": str(eff_iso) if eff_iso is not None else None,
            "perimeter_enforced": eff_iso is not None,
            "child_process_propagation": "AWAConfig.child_env() for AWA subprocesses; external runtime workers require host verification",
            "device_id": self.config.device_id,
            "environment_id": self.config.environment_id,
            "environment_key": self.config.environment_key,
            "identity_source": self.config.identity_source or {"environment_id": "config", "device_id": "config"},
            **self._identity_hint(),
            "events": self.conn.execute("SELECT COUNT(*) FROM events").fetchone()[0],
            "runs": self.conn.execute("SELECT COUNT(*) FROM run_state").fetchone()[0],
            "pending": self.conn.execute("SELECT COUNT(*) FROM run_state WHERE status='OPEN'").fetchone()[0],
            "retracted": self.conn.execute("SELECT COUNT(*) FROM retractions").fetchone()[0],
        }


def _summarize_env_profile(profile: Dict[str, Any]) -> Dict[str, Any]:
    caps = profile.get("capabilities") or {}
    summary_caps: Dict[str, str] = {}
    for k, v in sorted(caps.items()):
        if k.startswith("_"):
            continue
        if isinstance(v, dict) and "status" in v:
            summary_caps[k] = str(v["status"])
        elif isinstance(v, str):
            summary_caps[k] = v
    return {
        "environment_key": profile.get("environment_key"),
        "device_id": profile.get("device_id"),
        "environment_id": profile.get("environment_id"),
        "last_verified": profile.get("last_verified"),
        "source_event_id": profile.get("source_event_id"),
        "capabilities_summary": summary_caps,
    }


def _project_run_reconciliation(
    rec_obj: Optional[Dict[str, Any]],
    exe_obj: Optional[Dict[str, Any]],
    reroute_objs: List[Dict[str, Any]],
    *,
    rec_events_meta: Optional[List[Dict[str, Any]]] = None,
    first_exec_occurred_at: Optional[str] = None,
    vault_lesson_index: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Optional[Dict[str, Any]]:
    if rec_obj is None and exe_obj is None and not reroute_objs:
        return None
    has_evidence_fields = bool(reroute_objs)
    for obj in (rec_obj, exe_obj):
        if isinstance(obj, dict) and any(
            k in obj for k in (
                "plan_id", "planned_steps", "reconciliation_level",
                "reconciles_plan_id", "executed_units", "telemetry_raw", "verification_results",
                "budget_timing", "prior_lessons_consulted", "economic_comparison", "missed_opportunities",
            )
        ):
            has_evidence_fields = True
            break
    if not has_evidence_fields:
        return {
            "valid": True,
            "status": "HISTORICAL_UNVERIFIED",
            "reconciliation_level": "SUMMARY",
            "reconciled_against": None,
            "plan_chain": [],
            "quantitative_verification": "UNAVAILABLE",
            "telemetry_verification": "UNAVAILABLE",
            "verification_limits": ["no_reconciliation_or_verification_evidence"],
            "errors": [],
            "summary": {"planned_steps_count": 0, "executed_units_count": 0, "reroutes_count": 0},
        }
    return reconcile_run_plan_and_execution(
        rec_obj, exe_obj, reroute_objs,
        rec_events_meta=rec_events_meta,
        first_exec_occurred_at=first_exec_occurred_at,
        vault_lesson_index=vault_lesson_index,
    )


def _compute_evaluative_run_counts(runs: List[Dict[str, Any]]) -> Dict[str, Any]:
    positive = {"FIRST_PASS_ACCEPTED", "MINOR_CORRECTION"}
    negative_or_rework = {"MAJOR_CORRECTION", "FAILED", "REROUTED"}
    non_eval = {"OUTCOME_UNKNOWN", "ABANDONED", "PENDING"}
    verified_pos = step_verified_pos = partial_pos = historical_unverified_pos = recon_verified = 0
    telemetry_verified_pos = neg = non_e = inconsistent_recon = 0
    confirmed_human = confirmed_first_pass = verified_human = 0
    unsubstantiated_claims = model_reported_claims = source_ref_claims = behavioral_pos = tech_only_no_fb = 0
    for r in runs:
        out = str(r.get("outcome") or "OUTCOME_UNKNOWN").upper()
        rstat = str(r.get("reconciliation_status") or "").upper()
        tstat = str(r.get("telemetry_verification") or "").upper()
        astat = str(r.get("acceptance_status") or "").upper()
        tech_st = str(r.get("technical_status") or "").upper()
        deliv_st = str(r.get("delivery_status") or "").upper()
        sigs = set(r.get("behavioral_signals") or [])
        human_acc = (
            bool(r.get("human_acceptance_confirmed"))
            if "human_acceptance_confirmed" in r
            else (astat in {"CONFIRMED_HUMAN_ACCEPTED", "CONFIRMED_AFTER_CORRECTION"})
        )
        first_pass_ok = (
            bool(r.get("confirmed_first_pass"))
            if "confirmed_first_pass" in r
            else (human_acc and out == "FIRST_PASS_ACCEPTED" and not r.get("first_pass_disqualified"))
        )
        if astat in {
            "UNSUBSTANTIATED_SELF_DECLARED",
            "UNVERIFIED_ATTESTATION_CLAIM",
            "ACCEPTANCE_CONTRADICTS_DELIVERY",
            "ACCEPTANCE_BEFORE_DELIVERY",
            "ACCEPTANCE_TARGET_MISMATCH",
        }:
            unsubstantiated_claims += 1
        elif astat == "MODEL_REPORTED_UNVERIFIED":
            model_reported_claims += 1
        elif astat == "SOURCE_REFERENCED_UNVERIFIED":
            source_ref_claims += 1

        if human_acc:
            confirmed_human += 1
            if first_pass_ok:
                confirmed_first_pass += 1

        if rstat == "INCONSISTENT":
            inconsistent_recon += 1
            continue
        if out in positive:
            if rstat in {"VERIFIED", "SUMMARY_VERIFIED"}:
                recon_verified += 1
            contradicts_quality = (tech_st in {"FAILED", "PARTIAL", "NOT_PERFORMED"} or deliv_st == "CONTRADICTORY")
            if (out == "FIRST_PASS_ACCEPTED" and not human_acc) or contradicts_quality:
                if rstat == "PARTIAL":
                    partial_pos += 1
                else:
                    historical_unverified_pos += 1
            elif rstat in {"VERIFIED", "SUMMARY_VERIFIED"}:
                verified_pos += 1
                if rstat == "VERIFIED":
                    step_verified_pos += 1
                if tstat == "VERIFIED":
                    telemetry_verified_pos += 1
                if human_acc:
                    verified_human += 1
            elif rstat == "PARTIAL":
                partial_pos += 1
            else:
                # HISTORICAL_UNVERIFIED or missing reconciliation_status keeps positive historical weight
                # without inflating verified or confirmed human acceptance counts.
                historical_unverified_pos += 1
        elif out in negative_or_rework or "explicit_rejection" in sigs or "explicitly_abandoned" in sigs:
            neg += 1
        elif out in non_eval:
            non_e += 1
            if tech_st == "PASSED" or deliv_st == "DELIVERED":
                tech_only_no_fb += 1
            if astat in {"BEHAVIORAL_SIGNAL_ONLY", "BEHAVIORAL_EXTENSION_ONLY"} or (sigs & POSITIVE_BEHAVIORAL_SIGNALS):
                behavioral_pos += 1
        else:
            non_e += 1
    partial_or_unverified_pos = partial_pos + historical_unverified_pos
    pos = verified_pos + partial_or_unverified_pos
    evaluative = pos + neg + inconsistent_recon
    return {
        "total_closed": evaluative + non_e,
        "evaluative_closed": evaluative,
        "positive_outcomes": pos,
        "reconciliation_verified_outcomes": recon_verified,
        "verified_positive_outcomes": verified_pos,
        "step_reconciled_verified_outcomes": step_verified_pos,
        "telemetry_verified_positive_outcomes": telemetry_verified_pos,
        "partial_positive_outcomes": partial_pos,
        "historical_unverified_positive_outcomes": historical_unverified_pos,
        "partial_or_unverified_positive_outcomes": partial_or_unverified_pos,
        "confirmed_human_accepted_outcomes": confirmed_human,
        "confirmed_first_pass_accepted_outcomes": confirmed_first_pass,
        "verified_human_accepted_outcomes": verified_human,
        "unsubstantiated_acceptance_claims": unsubstantiated_claims,
        "model_reported_acceptance_outcomes": model_reported_claims,
        "source_referenced_acceptance_outcomes": source_ref_claims,
        "behavioral_positive_outcomes": behavioral_pos,
        "technically_completed_without_feedback": tech_only_no_fb,
        "negative_or_rework_outcomes": neg,
        "inconsistent_reconciliation_outcomes": inconsistent_recon,
        "non_evaluative_closed": non_e,
        "has_precautionary_negative_signal": (neg >= 1 or inconsistent_recon >= 1),
        "indicative_sample_maturity": verified_pos >= 3,
        "human_acceptance_maturity": verified_human >= 3,
        "economic_evidence_maturity": telemetry_verified_pos >= 3,
        "meets_minimum_sample_floor": evaluative >= 3,
        "auto_override_allowed": False,
    }


def _group_environment_lessons(
    observations: List[Dict[str, Any]],
    *,
    target_environment_key: Optional[str],
    target_device_id: Optional[str],
    capability: Optional[str],
    query: Optional[str],
    include_device: bool,
    limit: int,
    include_superseded: bool = False,
    excluded_out: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    cap_tok = normalize_token(capability) if capability else None
    q_tok = (query or "").strip().lower()
    env_lower = (target_environment_key or "").lower()
    dev_prefix = f"{safe_slug(target_device_id)}__".lower() if target_device_id else ""

    groups: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = {}
    for item in observations:
        kind = str(item.get("kind") or "pattern")
        oid = str(item.get(f"{kind}_id") or item.get("pattern_id") or item.get("skill_id") or "")
        ekey = str(item.get("environment_key") or "")
        haystack = " ".join(
            str(x) for x in (
                oid, item.get("applies_when") or "", item.get("notes") or "",
                item.get("task_family") or "", json.dumps(item.get("metrics") or {}, ensure_ascii=False),
            )
        ).lower()
        env_match = bool(env_lower and ekey.lower() == env_lower)
        dev_match = bool(include_device and dev_prefix and ekey.lower().startswith(dev_prefix))
        cap_match = bool(cap_tok and (cap_tok in normalize_token(haystack) or capability.lower() in haystack))
        q_match = bool(q_tok and q_tok in haystack)
        if not (env_match or dev_match or cap_match or q_match):
            continue
        if (cap_tok and not cap_match) or (q_tok and not q_match):
            continue
        gkey = (kind, oid, ekey.lower())
        groups.setdefault(gkey, []).append(item)

    grouped_out: List[Tuple[Tuple[int, int, int, str, str], Dict[str, Any]]] = []
    for (kind, oid, _), items in groups.items():
        items_sorted = sorted(items, key=lambda x: (str(x.get("observed_at") or ""), str(x.get("source_event_id") or "")), reverse=True)
        latest = dict(items_sorted[0])
        outcomes = {str(x.get("outcome") or "").upper() for x in items_sorted if x.get("outcome")}
        applies_set = {str(x.get("applies_when") or "") for x in items_sorted}
        scopes_set = {str((x.get("lesson") or {}).get("scope") or "") for x in items_sorted}
        has_conflict = len(outcomes) > 1 or len(applies_set) > 1 or len(scopes_set) > 1
        distinct_history = [
            {
                "outcome": x.get("outcome"),
                "applies_when": x.get("applies_when"),
                "scope": (x.get("lesson") or {}).get("scope"),
                "observed_at": x.get("observed_at"),
                "source_event_id": x.get("source_event_id"),
            }
            for x in items_sorted
        ]
        latest["observation_count"] = len(items_sorted)
        latest["has_conflicting_outcomes"] = len(outcomes) > 1
        latest["has_distinct_conditions"] = has_conflict
        unverified_accept_claim = latest.get("acceptance_status") in {
            "UNSUBSTANTIATED_SELF_DECLARED",
            "UNVERIFIED_ATTESTATION_CLAIM",
            "MODEL_REPORTED_UNVERIFIED",
            "SOURCE_REFERENCED_UNVERIFIED",
            "ACCEPTANCE_CONTRADICTS_DELIVERY",
            "ACCEPTANCE_BEFORE_DELIVERY",
            "ACCEPTANCE_TARGET_MISMATCH",
        }
        tv_obs = latest.get("technical_verification") or {}
        tv_limits_obs = set(tv_obs.get("limits") or []) if isinstance(tv_obs, dict) else set()
        tv_st_obs = str(tv_obs.get("status") or "").upper()
        tv_contradicts = (
            tv_st_obs in {"FAILED", "PARTIAL", "CONTRADICTORY", "NOT_PERFORMED"}
            or (tv_st_obs == "REPORTED_UNVERIFIABLE" and str(tv_obs.get("claimed_status") or "").upper() == "PASSED")
            or bool(tv_limits_obs & {
                "claimed_passed_contradicts_negative_evidence",
                "partial_results_do_not_verify_full_pass",
                "contradictory_result_item",
                "results_contain_only_not_executed_checks",
            })
        )
        latest["requires_current_verification"] = (
            has_conflict
            or unverified_accept_claim
            or tv_contradicts
            or any(o in {"RESTRICTED", "FAILED", "STALE", "PARTIALLY_VALIDATED", "SUPERSEDED", "OBSOLETE", "REVOKED"} for o in outcomes)
        )
        is_sup = _is_lesson_superseded(latest)
        latest["superseded"] = is_sup
        latest["usable_as_current_evidence"] = not is_sup
        latest["technical_verified"] = bool(latest.get("technical_verified"))
        latest["human_acceptance_confirmed"] = bool(latest.get("human_acceptance_confirmed"))
        latest["fast_path_eligible"] = bool(
            not is_sup
            and not latest["requires_current_verification"]
            and (
                latest["human_acceptance_confirmed"]
                or (str(latest.get("outcome") or "").upper() == "VALIDATED" and latest["technical_verified"])
            )
        )
        latest["distinct_conditions_or_conflicts"] = distinct_history
        if is_sup and not include_superseded:
            if excluded_out is not None:
                excluded_out.append({
                    "kind": kind,
                    f"{kind}_id": oid,
                    "environment_key": latest.get("environment_key"),
                    "outcome": latest.get("outcome"),
                    "source_event_id": latest.get("source_event_id"),
                    "reason": "superseded_or_obsolete",
                })
            continue
        is_exact_env = 1 if (env_lower and str(latest.get("environment_key") or "").lower() == env_lower) else 0
        is_high_signal = 1 if (
            latest["requires_current_verification"]
            or oid.startswith("strategy.")
            or bool((latest.get("metrics") or {}).get("reusable_strategy"))
        ) else 0
        is_query_hit = 1 if (cap_tok or q_tok) else 0
        sort_key = (is_query_hit, is_high_signal, is_exact_env, str(latest.get("observed_at") or ""), str(latest.get("source_event_id") or ""))
        grouped_out.append((sort_key, latest))

    grouped_out.sort(key=lambda pair: pair[0], reverse=True)
    return [pair[1] for pair in grouped_out[:limit]]


class ReadOnlyVaultReader:
    """Pure-JSON, zero-write Vault reader (no mkdir, no SQLite, no WAL/SHM)."""

    def __init__(self, *, vault_root: Path, device_id: str, environment_id: str,
                 index_only: bool = False, identity_source: Optional[Dict[str, str]] = None,
                 mode: str = "LOCAL", shared_provider: Optional[str] = None,
                 isolated_root: Optional[Path] = None, config_path: Optional[Path] = None,
                 acceptance_verifier: Optional[Callable[[Dict[str, Any]], bool]] = None,
                 verification_verifier: Optional[Callable[[Dict[str, Any]], bool]] = None):
        eff_iso = resolve_isolated_root(cli_isolated_root=isolated_root)
        self.root = _ensure_within_perimeter(Path(os.path.expanduser(str(vault_root))), eff_iso, "vault_root")
        self.events_root = _ensure_within_perimeter(self.root / "events", eff_iso, "events_root")
        self.index_root = _ensure_within_perimeter(self.root / "index", eff_iso, "index_root")
        self.isolated_root = eff_iso
        self.config_path = Path(config_path).resolve() if config_path else None
        self.acceptance_verifier = acceptance_verifier
        self.verification_verifier = verification_verifier
        self.device_id = device_id
        self.environment_id = environment_id
        self.index_only = index_only
        self.identity_source = identity_source or {"environment_id": "config", "device_id": "config"}
        self.mode = mode
        self.shared_provider = shared_provider
        if not self.events_root.exists() and not self.index_root.exists():
            raise FileNotFoundError(f"AWA Vault not found at {self.root}")
        self._loaded = False
        self._manifest: Optional[Dict[str, Any]] = None
        self._events_by_id: Dict[str, Dict[str, Any]] = {}
        self._retractions: Dict[str, Dict[str, Any]] = {}
        self._runs: Dict[str, Dict[str, Any]] = {}
        self._profiles: Dict[str, Dict[str, Any]] = {}
        self._resource_obs: List[Dict[str, Any]] = []
        self._pattern_obs: List[Dict[str, Any]] = []
        self._skill_obs: List[Dict[str, Any]] = []
        self._completeness = "COMPLETE"
        self._completeness_scope = "local_vault_events_only"
        self._source = "events_memory_scan"
        self._completeness_note: Optional[str] = None
        self._index_lag_events = 0
        self._late_events_detected = 0
        self._files_examined = 0
        self._temp_files_ignored = 0
        self._usable_events = 0
        self._ignored_events = 0
        self._unknown_event_types = 0
        self._suspected_retraction_files = 0
        self._retractions_verifiable = True
        self._anomalies: Dict[str, int] = {
            "invalid_json": 0,
            "unreadable_file": 0,
            "missing_required_fields": 0,
            "invalid_structure": 0,
            "invalid_retraction": 0,
            "conflicting_duplicate_id": 0,
            "enumeration_error": 0,
            "corrupt_index": 0,
        }

    @property
    def environment_key(self) -> str:
        return f"{safe_slug(self.device_id)}__{safe_slug(self.environment_id)}"

    def _read_json_if_exists(self, path: Path, *, expected_type: Optional[type] = None, track_index_corruption: bool = False) -> Any:
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            if track_index_corruption:
                self._anomalies["corrupt_index"] += 1
            return None
        if expected_type is not None and not isinstance(data, expected_type):
            if track_index_corruption:
                self._anomalies["corrupt_index"] += 1
            return None
        return data

    def _load(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        self._manifest = self._read_json_if_exists(
            self.index_root / "manifest.json", expected_type=dict, track_index_corruption=True
        )
        if self.index_only or not self.events_root.exists():
            self._load_from_indexes()
            return
        self._load_from_events()

    def _load_from_indexes(self) -> None:
        self._source = "index_only"
        self._retractions_verifiable = False
        if not self.index_root.exists():
            raise FileNotFoundError(f"AWA Vault index directory not found at {self.index_root}")
        recent = self._read_json_if_exists(self.index_root / "recent-runs.json", expected_type=list, track_index_corruption=True) or []
        pending = self._read_json_if_exists(self.index_root / "pending.json", expected_type=list, track_index_corruption=True) or []
        for r in recent:
            if isinstance(r, dict) and r.get("run_id"):
                self._runs[r["run_id"]] = dict(r)
        for p in pending:
            if isinstance(p, dict) and p.get("run_id") and p["run_id"] not in self._runs:
                self._runs[p["run_id"]] = {**p, "status": "OPEN", "outcome": "PENDING"}
        for prof in (self._read_json_if_exists(self.index_root / "environments.json", expected_type=list, track_index_corruption=True) or []):
            if isinstance(prof, dict) and prof.get("environment_key"):
                self._profiles[prof["environment_key"]] = dict(prof)
        for cap in (self._read_json_if_exists(self.index_root / "capability-view.json", expected_type=list, track_index_corruption=True) or []):
            if isinstance(cap, dict):
                self._resource_obs.append(dict(cap))
        for item in (self._read_json_if_exists(self.index_root / "patterns.json", expected_type=list, track_index_corruption=True) or []):
            if isinstance(item, dict):
                entry = dict(item)
                is_sup = bool(entry.get("superseded")) or _is_lesson_superseded(entry)
                entry["superseded"] = is_sup
                entry["usable_as_current_evidence"] = not is_sup
                if entry.get("kind") == "skill":
                    self._skill_obs.append(entry)
                else:
                    self._pattern_obs.append(entry)
        if self._anomalies["corrupt_index"] > 0:
            self._completeness = "PARTIAL_CORRUPT_INDEX"
            self._completeness_note = "One or more index/*.json files could not be parsed cleanly; treat indexed views as partial."
        else:
            self._completeness = "PARTIAL_INDEX_ONLY"
            self._completeness_note = "Derived from index/*.json only; uncompacted, late-arriving, or retraction events may be absent."

    def _note_retraction_risk(self, filename: str, ev_type: Any = None) -> None:
        if "retract" in filename.lower() or "retract" in str(ev_type or "").lower():
            self._suspected_retraction_files += 1

    def _load_from_events(self) -> None:
        self._source = "events_memory_scan"
        raw_events: List[Dict[str, Any]] = []
        json_paths: List[Path] = []

        def _on_walk_err(_exc: OSError) -> None:
            self._anomalies["enumeration_error"] += 1

        try:
            for dirpath, dirnames, filenames in os.walk(self.events_root, onerror=_on_walk_err):
                dirnames.sort()
                for fname in sorted(filenames):
                    fpath = Path(dirpath) / fname
                    if fname.startswith(".tmp-"):
                        self._temp_files_ignored += 1
                        continue
                    if fpath.suffix.lower() != ".json":
                        continue
                    json_paths.append(fpath)
        except OSError:
            self._anomalies["enumeration_error"] += 1

        for path in sorted(json_paths):
            self._files_examined += 1
            try:
                raw_text = path.read_text(encoding="utf-8")
            except Exception:
                self._anomalies["unreadable_file"] += 1
                self._ignored_events += 1
                self._note_retraction_risk(path.name)
                continue
            try:
                ev = json.loads(raw_text)
            except Exception:
                self._anomalies["invalid_json"] += 1
                self._ignored_events += 1
                self._note_retraction_risk(path.name)
                continue
            if not isinstance(ev, dict):
                self._anomalies["invalid_structure"] += 1
                self._ignored_events += 1
                self._note_retraction_risk(path.name)
                continue
            if not {"event_id", "event_type", "occurred_at", "schema_version", "payload"}.issubset(ev):
                self._anomalies["missing_required_fields"] += 1
                self._ignored_events += 1
                self._note_retraction_risk(path.name, ev.get("event_type"))
                continue
            eid = ev.get("event_id")
            etype = ev.get("event_type")
            ts = ev.get("occurred_at")
            payload = ev.get("payload")
            if (
                not _non_empty_str(eid)
                or not _non_empty_str(etype)
                or not _non_empty_str(ts)
                or not _non_empty_str(ev.get("schema_version"))
                or not isinstance(payload, dict)
            ):
                self._anomalies["invalid_structure"] += 1
                self._ignored_events += 1
                self._note_retraction_risk(path.name, etype)
                continue
            if etype in EVENT_TYPES:
                payload_errs = _validate_payload(etype, ev, payload)
                if etype == "event.retracted" and not (isinstance(eid, str) and ULID_RE.match(eid)):
                    payload_errs.append("event_id must be a ULID")
                if payload_errs:
                    if etype == "event.retracted":
                        self._anomalies["invalid_retraction"] += 1
                    else:
                        self._anomalies["invalid_structure"] += 1
                    self._ignored_events += 1
                    self._note_retraction_risk(path.name, etype)
                    continue
            if eid in self._events_by_id:
                existing_canon = json.dumps(self._events_by_id[eid], sort_keys=True, ensure_ascii=False)
                incoming_canon = json.dumps(ev, sort_keys=True, ensure_ascii=False)
                if existing_canon != incoming_canon:
                    self._anomalies["conflicting_duplicate_id"] += 1
                    self._ignored_events += 1
                    self._note_retraction_risk(path.name, etype)
                continue
            if etype not in EVENT_TYPES and etype not in RESERVED_EVENT_TYPES:
                self._unknown_event_types += 1
            self._events_by_id[eid] = ev
            raw_events.append(ev)
            self._usable_events += 1

        ordered = sorted(raw_events, key=lambda e: (str(e.get("occurred_at") or ""), str(e.get("event_id") or "")))
        for ev in ordered:
            if ev["event_type"] == "event.retracted":
                payload = ev.get("payload") or {}
                target = payload.get("target_event_id")
                if isinstance(target, str) and target and target != ev["event_id"] and target not in self._retractions:
                    self._retractions[target] = {
                        "target_event_id": target,
                        "target_event_type": payload.get("target_event_type") or (self._events_by_id.get(target) or {}).get("event_type"),
                        "reason": payload.get("reason"),
                        "retracted_at": ev["occurred_at"],
                        "retraction_event_id": ev["event_id"],
                    }

        run_events: Dict[str, List[Dict[str, Any]]] = {}
        for ev in ordered:
            eid = ev["event_id"]
            if ev["event_type"] == "event.retracted" or eid in self._retractions:
                continue
            etype = ev["event_type"]
            payload = ev.get("payload") or {}
            ts = ev["occurred_at"]
            rid = ev.get("run_id")
            if etype == "run.started" and rid:
                desc = (ev.get("summary") or payload.get("description") or ev.get("task_family") or ev.get("project_id") or "run").strip()
                self._runs[rid] = {
                    "run_id": rid,
                    "project_id": ev.get("project_id"),
                    "task_family": normalize_token(ev.get("task_family")),
                    "description": desc,
                    "environment": ev.get("environment"),
                    "device_id": ev.get("device_id"),
                    "architect_version": ev.get("architect_version"),
                    "status": "OPEN",
                    "outcome": "PENDING",
                    "started_at": ts,
                    "ended_at": None,
                    "failure_mode": None,
                    "notes": None,
                    "reroute_count": 0,
                    "reconciliation_status": None,
                    "updated_at": ts,
                }
            elif etype in {"run.recommended", "run.execution", "run.rerouted", "run.closed"} and rid:
                run_events.setdefault(rid, []).append(ev)
            elif etype == "environment.profile_published":
                env_id = str(payload.get("environment_id") or ev.get("environment") or "unknown")
                dev_id = str(payload.get("device_id") or ev.get("device_id") or "unknown")
                env_key = str(payload.get("environment_key") or f"{safe_slug(dev_id)}__{safe_slug(env_id)}")
                lv = payload.get("last_verified") or ts
                prev = self._profiles.get(env_key)
                if prev is None or lv >= prev["last_verified"]:
                    self._profiles[env_key] = {
                        "environment_key": env_key,
                        "device_id": dev_id,
                        "environment_id": env_id,
                        "session_id": payload.get("session_id"),
                        "capabilities": payload.get("capabilities") or {},
                        "last_verified": lv,
                        "source_event_id": eid,
                    }
            elif etype == "capability.observed":
                notes = payload.get("notes")
                lesson = parse_lesson_notes(notes)
                cap_entry: Dict[str, Any] = {
                    "resource_id": payload.get("resource_id") or "unknown",
                    "environment_key": payload.get("environment_key"),
                    "task_family": normalize_token(payload.get("task_family") or ev.get("task_family")),
                    "capability": normalize_token(payload.get("capability")),
                    "assessment": payload.get("assessment"),
                    "confidence": payload.get("confidence"),
                    "evidence_type": payload.get("evidence_type"),
                    "observed_at": payload.get("observed_at") or ts,
                    "configuration": payload.get("configuration") or {},
                    "metrics": payload.get("metrics") or {},
                    "notes": notes,
                    "applies_when": payload.get("applies_when") or lesson.get("applies_when"),
                    "lesson": lesson,
                    "source_event_id": eid,
                    "recorded_by": {"environment": ev.get("environment"), "device_id": ev.get("device_id")},
                }
                if payload.get("acceptance") is not None or payload.get("technical_verification") is not None:
                    cap_entry.update(AWAVault._lesson_observation_r1_fields(
                        {**payload, "outcome": payload.get("outcome") or "OUTCOME_UNKNOWN"},
                        architect_version=ev.get("architect_version"),
                        acceptance_verifier=self.acceptance_verifier,
                        verification_verifier=self.verification_verifier,
                    ))
                self._resource_obs.append(cap_entry)
            elif etype in {"pattern.observed", "skill.observed"}:
                kind = "skill" if etype.startswith("skill") else "pattern"
                oid = payload.get("skill_id") if kind == "skill" else payload.get("pattern_id")
                notes = payload.get("notes")
                lesson = parse_lesson_notes(notes)
                entry = {
                    "kind": kind,
                    f"{kind}_id": oid,
                    "version": payload.get("version"),
                    "outcome": payload.get("outcome"),
                    "environment_key": payload.get("environment_key"),
                    "task_family": normalize_token(payload.get("task_family") or ev.get("task_family")),
                    "metrics": payload.get("metrics") or {},
                    "observed_at": payload.get("observed_at") or ts,
                    "observation_id": str(payload.get("observation_id") or eid),
                    "source_event_id": eid,
                    "recorded_by": {"environment": ev.get("environment"), "device_id": ev.get("device_id")},
                    "applies_when": payload.get("applies_when") or lesson.get("applies_when"),
                    "lesson": lesson,
                    "notes": notes,
                    **AWAVault._lesson_observation_r1_fields(
                        payload, architect_version=ev.get("architect_version"),
                        acceptance_verifier=self.acceptance_verifier,
                        verification_verifier=self.verification_verifier,
                    ),
                }
                is_sup = _is_lesson_superseded(entry)
                entry["superseded"] = is_sup
                entry["usable_as_current_evidence"] = not is_sup
                (self._skill_obs if kind == "skill" else self._pattern_obs).append(entry)

        vault_lesson_index: Dict[str, Dict[str, Any]] = {}
        for l_item in (self._pattern_obs + self._skill_obs + self._resource_obs):
            seid = l_item.get("source_event_id")
            if seid:
                vault_lesson_index[seid] = {
                    "retracted": False,
                    "superseded": bool(l_item.get("superseded")) or _is_lesson_superseded(l_item),
                    "event_type": None,
                }
        for ret_eid in self._retractions:
            vault_lesson_index[ret_eid] = {
                "retracted": True,
                "superseded": False,
                "event_type": None,
            }

        for rid, run_row in self._runs.items():
            reroutes = 0
            first_rec = None
            last_exe = None
            first_exec_occurred_at: Optional[str] = None
            rec_events_meta: List[Dict[str, Any]] = []
            reroute_list: List[Dict[str, Any]] = []
            closed_events: List[Dict[str, Any]] = []
            timeline_events: List[Dict[str, Any]] = []
            closed_at = None
            closed_payload: Dict[str, Any] = {}
            closed_arch_version = run_row.get("architect_version")
            updated = run_row["updated_at"]
            for ev in run_events.get(rid, []):
                ts = ev["occurred_at"]
                if ts > updated:
                    updated = ts
                et = ev["event_type"]
                pl = ev.get("payload") or {}
                if et == "run.recommended":
                    if first_rec is None:
                        first_rec = pl
                    rec_events_meta.append({"event_id": ev.get("event_id"), "occurred_at": ts, "payload": pl})
                elif et == "run.execution":
                    if first_exec_occurred_at is None:
                        first_exec_occurred_at = ts
                    last_exe = pl
                    timeline_events.append({"event_id": ev.get("event_id"), "event_type": et, "occurred_at": ts, "payload": pl})
                elif et == "run.rerouted":
                    reroutes += 1
                    reroute_list.append(pl)
                elif et == "run.closed":
                    closed_at = ts
                    closed_payload = pl
                    closed_arch_version = ev.get("architect_version") or closed_arch_version
                    closed_events.append({"event_id": ev.get("event_id"), "occurred_at": ts, "payload": pl})
                    timeline_events.append({"event_id": ev.get("event_id"), "event_type": et, "occurred_at": ts, "payload": pl})
            recon = _project_run_reconciliation(
                first_rec, last_exe, reroute_list,
                rec_events_meta=rec_events_meta,
                first_exec_occurred_at=first_exec_occurred_at,
                vault_lesson_index=vault_lesson_index or None,
            )
            folded = _fold_run_r1_dimensions(timeline_events, verification_verifier=self.verification_verifier)
            exec_st = folded["execution_status"]
            out_st = folded["output_status"]
            deliv_st = folded["delivery_status"]
            tv_summary = folded["technical_verification"]
            run_row["reroute_count"] = reroutes
            run_row["reconciliation_status"] = recon["status"] if recon else None
            run_row["telemetry_verification"] = recon.get("telemetry_verification") if recon else None
            if recon:
                run_row["reconciliation"] = recon
            run_row["execution_status"] = exec_st
            run_row["output_status"] = out_st
            run_row["delivery_status"] = deliv_st
            run_row["delivery_version"] = folded["delivery_version"]
            run_row["technical_status"] = tv_summary["status"]
            contradictions = list(folded["contradictions"])
            run_row["updated_at"] = updated
            if closed_at:
                raw_out = str(closed_payload.get("outcome", "OUTCOME_UNKNOWN")).upper()
                if raw_out not in ALLOWED_OUTCOMES:
                    raw_out = "OUTCOME_UNKNOWN"
                acc_eval = _evaluate_acceptance_state(
                    outcome=raw_out,
                    architect_version=closed_arch_version,
                    closed_events=closed_events,
                    recon=recon,
                    run_id=rid,
                    delivery_status=deliv_st,
                    delivered_at=folded["delivered_at"],
                    delivery_id=folded["current_delivery_id"],
                    current_delivery_version=folded["delivery_version"],
                    current_artifact_version=folded["current_artifact_version"],
                    closed_event_contexts=folded["closed_event_contexts"],
                    technical_status=tv_summary["status"],
                    acceptance_verifier=self.acceptance_verifier,
                )
                for alim in acc_eval.get("acceptance_limits") or []:
                    if "contradicts" in alim or "mismatch" in alim or "before_delivery" in alim:
                        if alim not in contradictions:
                            contradictions.append(alim)
                run_row["status"] = "CLOSED"
                run_row["outcome"] = acc_eval["effective_outcome"]
                run_row["initial_outcome"] = acc_eval["initial_outcome"]
                run_row["outcome_history"] = acc_eval["outcome_history"]
                run_row["acceptance_status"] = acc_eval["acceptance_status"]
                run_row["acceptance_provenance"] = acc_eval["provenance"]
                run_row["provenance_verified"] = acc_eval["provenance_verified"]
                run_row["trust_boundary"] = acc_eval["trust_boundary"]
                run_row["reliability_tier"] = acc_eval["reliability_tier"]
                run_row["human_acceptance_confirmed"] = acc_eval["human_acceptance_confirmed"]
                run_row["confirmed_first_pass"] = acc_eval["confirmed_first_pass"]
                run_row["first_pass_disqualified"] = acc_eval["first_pass_disqualified"]
                run_row["behavioral_signals"] = acc_eval["behavioral_signals"]
                run_row["ended_at"] = closed_at
                run_row["failure_mode"] = closed_payload.get("failure_mode")
                run_row["notes"] = closed_payload.get("notes")
            run_row["technical_verification"] = {
                **tv_summary,
                "version_history": folded["version_history"],
                "delivery_history": folded["delivery_history"],
                "verification_history": folded["verification_history"],
                "rectification_history": folded["rectification_history"],
            }
            run_row["contradictions"] = contradictions

        if self._manifest and isinstance(self._manifest, dict):
            gen = str(self._manifest.get("generated_at") or "")
            idx_count = self._manifest.get("event_count")
            if isinstance(idx_count, int):
                self._index_lag_events = max(0, len(self._events_by_id) - idx_count)
            patterns_idx = self._read_json_if_exists(self.index_root / "patterns.json", expected_type=list, track_index_corruption=True)
            caps_idx = self._read_json_if_exists(self.index_root / "capability-view.json", expected_type=list, track_index_corruption=True)
            known_pattern_ids = {
                item["source_event_id"]
                for item in (patterns_idx or [])
                if isinstance(item, dict) and item.get("source_event_id")
            }
            known_cap_ids = {
                item["source_event_id"]
                for item in (caps_idx or [])
                if isinstance(item, dict) and item.get("source_event_id")
            }
            recent_idx = self._read_json_if_exists(self.index_root / "recent-runs.json", expected_type=list, track_index_corruption=True)
            pending_idx = self._read_json_if_exists(self.index_root / "pending.json", expected_type=list, track_index_corruption=True)
            known_runs = {
                r.get("run_id")
                for r in ((recent_idx or []) + (pending_idx or []))
                if isinstance(r, dict) and r.get("run_id")
            }
            if gen:
                for ev in self._events_by_id.values():
                    if str(ev.get("occurred_at") or "") <= gen and ev["event_id"] not in self._retractions:
                        et = ev["event_type"]
                        if et in {"pattern.observed", "skill.observed"} and patterns_idx is not None:
                            if ev["event_id"] not in known_pattern_ids:
                                self._late_events_detected += 1
                        elif et == "capability.observed" and caps_idx is not None:
                            if ev["event_id"] not in known_cap_ids:
                                self._late_events_detected += 1
                        elif et == "run.started" and recent_idx is not None:
                            if ev.get("run_id") not in known_runs and len(recent_idx) < 100:
                                self._late_events_detected += 1

        unreadable_cat = self._anomalies["invalid_json"] + self._anomalies["unreadable_file"] + self._anomalies["enumeration_error"]
        invalid_cat = (
            self._anomalies["missing_required_fields"]
            + self._anomalies["invalid_structure"]
            + self._anomalies["invalid_retraction"]
        )
        dup_cat = self._anomalies["conflicting_duplicate_id"]
        idx_cat = self._anomalies["corrupt_index"]
        active_cats = sum(1 for c in (unreadable_cat, invalid_cat, dup_cat, idx_cat) if c > 0)
        if active_cats == 0:
            self._completeness = "COMPLETE"
            self._retractions_verifiable = True
        else:
            self._retractions_verifiable = False
            if active_cats > 1:
                self._completeness = "PARTIAL_MIXED_ANOMALIES"
            elif unreadable_cat > 0:
                self._completeness = "PARTIAL_UNREADABLE_EVENTS"
            elif invalid_cat > 0:
                self._completeness = "PARTIAL_INVALID_EVENTS"
            elif dup_cat > 0:
                self._completeness = "PARTIAL_CONFLICTING_DUPLICATES"
            else:
                self._completeness = "PARTIAL_CORRUPT_INDEX"
            self._completeness_note = (
                f"Detected {sum(self._anomalies.values())} read/validation anomalies across local events/indexes; "
                "retractions cannot be verified completely."
            )

    def _read_meta(self) -> Dict[str, Any]:
        self._load()
        nonzero_anomalies = {k: v for k, v in self._anomalies.items() if v > 0}
        meta: Dict[str, Any] = {
            "read_only": True,
            "sqlite_touched": False,
            "source": self._source,
            "completeness": self._completeness,
            "completeness_scope": self._completeness_scope,
            "files_examined": self._files_examined,
            "usable_events": self._usable_events,
            "ignored_events": self._ignored_events,
            "temp_files_ignored": self._temp_files_ignored,
            "unknown_event_types": self._unknown_event_types,
            "anomalies": nonzero_anomalies,
            "suspected_retraction_files_affected": self._suspected_retraction_files,
            "retractions_verifiable": self._retractions_verifiable,
            "fast_path_safe": self._completeness == "COMPLETE" and self._retractions_verifiable,
            "requires_verification": (not self._retractions_verifiable) or (self._completeness != "COMPLETE"),
            "index_generated_at": self._manifest.get("generated_at") if isinstance(self._manifest, dict) else None,
            "index_lag_events": self._index_lag_events,
            "late_events_detected": self._late_events_detected,
        }
        if self._completeness_note:
            meta["completeness_note"] = self._completeness_note
        return meta

    def status(self) -> Dict[str, Any]:
        meta = self._read_meta()
        hint = host_environment_hint()
        extra: Dict[str, Any] = {"host_hint": hint} if hint else {"host_hint": None}
        if hint and hint.get("suggested_environment_id") and hint["suggested_environment_id"] != self.environment_id:
            s = hint["suggested_environment_id"]
            extra["identity_note"] = f"environment_id is '{self.environment_id}' but the host looks like '{s}'; if this is {s}, pass --environment-id {s} or set AWA_ENVIRONMENT_ID"
        if self.isolated_root is not None:
            cfg_sel_mode = "ISOLATED_PERIMETER"
        elif self.mode == "READ_ONLY_PATH":
            cfg_sel_mode = "READ_ONLY_VAULT_PATH"
        elif self.config_path is not None and not _is_within_dir(self.config_path, default_global_home()):
            cfg_sel_mode = "ALTERNATIVE_CONFIG"
        else:
            cfg_sel_mode = "GLOBAL_DEFAULT"
        return {
            "version": VERSION,
            "mode": self.mode,
            "shared_provider": self.shared_provider,
            "config_path": str(self.config_path) if self.config_path else None,
            "config_selection_mode": cfg_sel_mode,
            "vault_root": str(self.root),
            "index_root": str(self.index_root),
            "cache_db": None,
            "read_only": True,
            "isolation_mode": "ISOLATED" if self.isolated_root is not None else "ORDINARY",
            "isolated_root": str(self.isolated_root) if self.isolated_root is not None else None,
            "perimeter_enforced": self.isolated_root is not None,
            "child_process_propagation": "AWAConfig.child_env() for AWA subprocesses; external runtime workers require host verification",
            "device_id": self.device_id,
            "environment_id": self.environment_id,
            "environment_key": self.environment_key,
            "identity_source": self.identity_source,
            **extra,
            "events": len(self._events_by_id) if self._source == "events_memory_scan" else (self._manifest or {}).get("event_count"),
            "runs": len(self._runs),
            "pending": sum(1 for r in self._runs.values() if r.get("status") == "OPEN"),
            "retracted": len(self._retractions),
            "_read_meta": meta,
        }

    def pending(self, *, project_id: Optional[str] = None, task_family: Optional[str] = None,
                environment: Optional[str] = None, limit: int = 20) -> List[Dict[str, Any]]:
        self._load()
        tf = normalize_token(task_family)
        rows = []
        for r in self._runs.values():
            if r.get("status") != "OPEN":
                continue
            if project_id and str(r.get("project_id") or "").lower() != project_id.lower():
                continue
            if tf and str(r.get("task_family") or "").lower() != tf.lower():
                continue
            if environment and str(r.get("environment") or "").lower() != environment.lower():
                continue
            rows.append({
                "run_id": r["run_id"],
                "started_at": r.get("started_at"),
                "project_id": r.get("project_id"),
                "task_family": r.get("task_family"),
                "environment": r.get("environment"),
                "device_id": r.get("device_id"),
                "description": r.get("description"),
            })
        rows.sort(key=lambda x: str(x.get("started_at") or ""), reverse=True)
        return rows[:limit]

    def environment_profiles(self) -> List[Dict[str, Any]]:
        self._load()
        return sorted(self._profiles.values(), key=lambda x: str(x.get("last_verified") or ""), reverse=True)

    def retractions(self) -> List[Dict[str, Any]]:
        self._load()
        return sorted(self._retractions.values(), key=lambda x: str(x.get("retracted_at") or ""))

    def query_context(self, *, task_family: Optional[str] = None, capability: Optional[str] = None,
                      current_environment_only: bool = False, environment_key: Optional[str] = None,
                      limit: int = 5, query: Optional[str] = None, include_device: bool = False,
                      full_profiles: bool = False, include_superseded: bool = False) -> Dict[str, Any]:
        meta = self._read_meta()
        tf = normalize_token(task_family)
        cap_tok = normalize_token(capability) if capability else None
        obs_env = environment_key or (self.environment_key if current_environment_only else None)

        runs_all = list(self._runs.values())
        runs_filtered = []
        for r in runs_all:
            if tf and r.get("task_family") != tf:
                continue
            if current_environment_only:
                if str(r.get("environment") or "").lower() != self.environment_id.lower():
                    continue
                if r.get("device_id") and str(r["device_id"]).lower() != self.device_id.lower():
                    continue
            runs_filtered.append({
                "run_id": r["run_id"], "project_id": r.get("project_id"), "task_family": r.get("task_family"),
                "environment": r.get("environment"), "device_id": r.get("device_id"), "description": r.get("description"),
                "outcome": r.get("outcome"), "failure_mode": r.get("failure_mode"), "notes": r.get("notes"),
                "reroute_count": r.get("reroute_count", 0), "reconciliation_status": r.get("reconciliation_status"),
                "telemetry_verification": r.get("telemetry_verification"),
                "strategy_reconciliation": r.get("strategy_reconciliation") if "strategy_reconciliation" in r else ((r.get("reconciliation") or {}).get("strategy_reconciliation") if isinstance(r.get("reconciliation"), dict) else None),
                "technical_status": r.get("technical_status"),
                "delivery_status": r.get("delivery_status"),
                "execution_status": r.get("execution_status"),
                "output_status": r.get("output_status"),
                "delivery_version": r.get("delivery_version", 1),
                "technical_verification": r.get("technical_verification"),
                "contradictions": r.get("contradictions") or [],
                "acceptance_status": r.get("acceptance_status"),
                "human_acceptance_confirmed": bool(r.get("human_acceptance_confirmed")),
                "confirmed_first_pass": bool(r.get("confirmed_first_pass")),
                "acceptance_provenance": r.get("acceptance_provenance"),
                "provenance_verified": bool(r.get("provenance_verified")),
                "trust_boundary": r.get("trust_boundary"),
                "reliability_tier": r.get("reliability_tier"),
                "behavioral_signals": r.get("behavioral_signals") or [],
                "initial_outcome": r.get("initial_outcome"),
                "outcome_history": r.get("outcome_history") or [],
                "updated_at": r.get("updated_at"),
            })
        runs_filtered.sort(key=lambda x: str(x.get("updated_at") or ""), reverse=True)

        def filter_obs(items: List[Dict[str, Any]], *, match_cap: bool = False) -> List[Dict[str, Any]]:
            out = []
            for o in items:
                if tf and o.get("task_family") != tf:
                    continue
                if match_cap and cap_tok and o.get("capability") != cap_tok:
                    continue
                if obs_env and str(o.get("environment_key") or "").lower() != obs_env.lower():
                    continue
                out.append(o)
            out.sort(key=lambda x: (str(x.get("observed_at") or ""), str(x.get("source_event_id") or "")), reverse=True)
            return out[:limit]

        all_closed = [r for r in runs_all if r.get("status") == "CLOSED" and (not tf or r.get("task_family") == tf)]
        excluded_superseded: List[Dict[str, Any]] = []
        env_lessons = _group_environment_lessons(
            self._pattern_obs + self._skill_obs,
            target_environment_key=obs_env or self.environment_key,
            target_device_id=self.device_id,
            capability=capability,
            query=query,
            include_device=include_device,
            limit=limit,
            include_superseded=include_superseded,
            excluded_out=excluded_superseded,
        )
        if not self._retractions_verifiable:
            for item in env_lessons:
                item["requires_current_verification"] = True
                item["retraction_verification_status"] = "UNVERIFIABLE_DUE_TO_READ_ANOMALY"
        current_profile = self._profiles.get(self.environment_key)
        alternates = [
            (p if full_profiles else _summarize_env_profile(p))
            for p in self.environment_profiles()
            if p["environment_key"] != self.environment_key
        ][:limit]
        return {
            "current_environment": current_profile,
            "relevant_runs": runs_filtered[:limit],
            "resource_observations": filter_obs(self._resource_obs, match_cap=True),
            "pattern_observations": filter_obs(self._pattern_obs),
            "skill_observations": filter_obs(self._skill_obs),
            "environment_lessons": env_lessons,
            "excluded_superseded_lessons": excluded_superseded,
            "evaluative_run_counts": _compute_evaluative_run_counts(all_closed),
            "known_alternate_environments": alternates,
            "_read_meta": meta,
        }


def detect_local_capabilities() -> Dict[str, Any]:
    def run_tool(cmd: str, args: List[str]) -> Dict[str, Any]:
        """A tool counts as AVAILABLE only if it ran in this session, not merely because it is installed."""
        exe = shutil.which(cmd)
        if not exe:
            return {"status": "UNAVAILABLE", "evidence": "not_found"}
        try:
            p = subprocess.run([exe, *args], capture_output=True, text=True, timeout=4)
        except Exception as exc:
            return {"status": "UNAVAILABLE", "evidence": "installed_not_runnable", "note": type(exc).__name__}
        out = (p.stdout or p.stderr).strip().splitlines()
        if p.returncode != 0:
            return {"status": "UNAVAILABLE", "evidence": "installed_not_runnable", "note": f"exit {p.returncode}"}
        return {"status": "AVAILABLE", "evidence": "tested", "value": out[0][:180] if out else None}

    if os.name == "nt":
        shell_cap = run_tool("powershell", ["-NoProfile", "-Command", "Write-Output ok"])
        if shell_cap.get("evidence") == "not_found":
            shell_cap = run_tool("cmd", ["/c", "echo", "ok"])
        if shell_cap.get("status") == "AVAILABLE":
            shell_cap = {"status": "AVAILABLE", "evidence": "tested"}
    else:
        shell_cap = run_tool("sh", ["-c", "echo ok"])
        if shell_cap.get("status") == "AVAILABLE":
            shell_cap = {"status": "AVAILABLE", "evidence": "tested"}

    caps: Dict[str, Any] = {
        "os": {"status": "AVAILABLE", "evidence": "tested", "value": platform.platform()},
        "python": {"status": "AVAILABLE", "evidence": "tested", "value": platform.python_version()},
        "shell": shell_cap,
        "git": run_tool("git", ["--version"]),
    }
    return caps
